"""LINE webhook <-> Muse bridge.

Design goals:
  * Only the owner's LINE account can reach Muse; everyone else is ignored.
  * Zero push by default: answers go back as free replies. A reply token lasts
    about a minute, so an answer that takes longer is kept in an outbox and
    delivered when the owner taps the "查看結果" quick-reply button (which
    brings a fresh, free reply token).
  * Multi-turn: every message goes to the same Muse side chat, so Muse keeps
    the conversation. "/new" starts a fresh side chat.
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass, field

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse

from .line_api import FETCH_DATA, LineAPI, text_message, verify_signature, with_quick_reply
from .muse import MuseAuthError, MuseClient, MuseError, is_assistant
from .settings import Settings
from .store import Store
from .text import split_bubbles

log = logging.getLogger("bridge")

NEW_DATA = "action=new"
MAX_PER_REPLY = 5
BIND_TTL = 600          # seconds a binding code stays valid
BIND_MAX_TRIES = 5

HELP = (
    "直接輸入文字，就會傳給你的 Muse，回答會傳回這裡；同一個話題可以連續追問。\n\n"
    "Muse 想得久的時候會先回「處理中」，做完後按「查看結果」就能拿到回答（不占 LINE 的推播額度）。\n\n"
    "指令：\n"
    "/new  開一個新話題（Muse 新側聊）\n"
    "/status  檢查 Muse 連線和待看結果\n"
    "查看結果  取回做完的回答\n"
    "/help  顯示這段說明"
)

# 繁體觸發詞為主；簡體寫法保留為相容別名（舊版使用者習慣）。
FETCH_WORDS = {"查看結果", "結果", "查看结果", "结果", "?", "？", "/fetch", "/result"}
NEW_WORDS = {"/new", "/新話題", "新話題", "/新话题", "新话题"}
HELP_WORDS = {"/help", "help", "/說明", "說明", "/幫助", "幫助", "/帮助", "帮助"}
STATUS_WORDS = {"/status", "/狀態", "/状态"}


@dataclass
class Turn:
    text: str
    future: asyncio.Future
    started: float = field(default_factory=time.monotonic)


def friendly_error(e: Exception) -> str:
    if isinstance(e, MuseAuthError):
        return ("⚠️ Muse 登入已過期，這條訊息沒有送到 Muse。\n"
                "請在電腦瀏覽器開啟 muse.ai 確認已登入，複製新的 hatch_sess cookie，"
                "貼到設定網頁（桌面上的「LINE-Muse Setup」）第 2 步，然後再傳一次。")
    if isinstance(e, MuseError):
        return f"⚠️ 呼叫 Muse 出錯，這條訊息可能沒有送到：\n{e}"
    return f"⚠️ 橋接程式出錯：{type(e).__name__}: {e}"


class Bridge:
    def __init__(self, cfg: Settings, store: Store, muse: MuseClient, line: LineAPI):
        self.cfg, self.store, self.muse, self.line = cfg, store, muse, line
        self.queue: asyncio.Queue[Turn] = asyncio.Queue()
        self.current: Turn | None = None
        self.followup_until = 0.0
        self.bind_code: str | None = None
        self.bind_expires = 0.0
        self.bind_tries = 0
        self._tasks: set[asyncio.Task] = set()

    # -- owner binding ---------------------------------------------------------------
    def new_bind_code(self) -> str:
        self.bind_code = f"{secrets.randbelow(1_000_000):06d}"
        self.bind_expires = time.monotonic() + BIND_TTL
        self.bind_tries = 0
        return self.bind_code

    def bind_seconds_left(self) -> int:
        if not self.bind_code:
            return 0
        return max(0, int(self.bind_expires - time.monotonic()))

    async def _try_bind(self, ev: dict, uid: str, token: str | None) -> None:
        """No owner yet: the person who sends the code shown on the setup page becomes the owner."""
        msg = ev.get("message") or {}
        text = (msg.get("text") or "").strip() if ev.get("type") == "message" else ""
        live = bool(self.bind_code) and self.bind_seconds_left() > 0
        if live and uid and secrets.compare_digest(text.encode("utf-8"), self.bind_code.encode()):
            self.cfg.owner_user_id = uid
            self.cfg.save()
            self.bind_code = None
            log.info("owner bound")
            if token:
                await self.line.reply(token, [text_message("✅ 綁定成功！現在開始，你在這裡說的話都會傳給你的 Muse。\n\n" + HELP)])
            return
        if live and re.fullmatch(r"\d{6}", text):
            self.bind_tries += 1
            if self.bind_tries >= BIND_MAX_TRIES:
                self.bind_code = None
            if token:
                await self.line.reply(token, [text_message("驗證碼不正確。")])
            return
        if token and ev.get("type") in ("message", "follow"):
            await self.line.reply(token, [text_message(
                "這個 bot 還沒完成設定。\n請在電腦的設定頁面按「產生驗證碼」，再把 6 位數驗證碼傳到這裡。")])

    # -- lifecycle -------------------------------------------------------------------
    def spawn(self, coro) -> asyncio.Task:
        task = asyncio.create_task(self._guard(coro))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    @staticmethod
    async def _guard(coro):
        try:
            return await coro
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("background task failed")

    def start(self) -> None:
        self.spawn(self._worker())
        self.spawn(self._followup_loop())

    async def stop(self) -> None:
        for t in list(self._tasks):
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    @property
    def busy(self) -> bool:
        return self.current is not None or not self.queue.empty()

    # -- Muse side -------------------------------------------------------------------
    async def _ensure_thread(self) -> str:
        s = self.store
        if not s.thread_id:
            s.thread_id = await self.muse.new_thread(self.cfg.thread_title)
            s.last_seq, s.seq_initialized = 0, True
            s.save()
            log.info("created Muse side chat %s", s.thread_id)
        elif not s.seq_initialized:
            msgs = await self.muse.history(s.thread_id, 20)
            s.last_seq = max([int(m.get("seq") or 0) for m in msgs] or [0])
            s.seq_initialized = True
            s.save()
        return s.thread_id

    async def _ask(self, text: str) -> str:
        thread = await self._ensure_thread()
        r = await self.muse.send(text, thread, self.cfg.muse_wait)
        if r.text is None:
            return (f"Muse 在 {max(1, self.cfg.muse_wait // 60)} 分鐘內沒有回覆。"
                    "它可能還在做，之後的回答會自動收進「查看結果」。")
        if r.seq:
            self.store.last_seq = max(self.store.last_seq, r.seq)
            self.store.save()
        return r.text or "（Muse 回覆了，但沒有文字內容，可能是圖片或檔案，請到 Muse App 查看。）"

    async def _worker(self) -> None:
        while True:
            turn = await self.queue.get()
            self.current = turn
            try:
                result = await self._ask(turn.text)
            except asyncio.CancelledError:
                raise
            except Exception as e:  # report every failure back to LINE
                log.warning("Muse turn failed: %s", e)
                result = friendly_error(e)
            finally:
                self.current = None
                self.followup_until = time.monotonic() + self.cfg.followup_minutes * 60
            if not turn.future.done():
                turn.future.set_result(result)

    async def _followup_loop(self) -> None:
        """After a turn, watch the side chat for a while for extra Muse messages
        (Muse sometimes answers "on it" first and the real result later)."""
        while True:
            await asyncio.sleep(self.cfg.followup_interval)
            if self.busy or time.monotonic() > self.followup_until or not self.store.thread_id:
                continue
            try:
                msgs = await self.muse.history(self.store.thread_id, 10)
            except Exception as e:
                log.info("follow-up check failed: %s", e)
                continue
            if self.busy:
                continue
            new = sorted((m for m in msgs if is_assistant(m)
                          and int(m.get("seq") or 0) > self.store.last_seq),
                         key=lambda m: int(m.get("seq") or 0))
            if not new:
                continue
            self.store.last_seq = int(new[-1].get("seq") or 0)
            bubbles: list[str] = []
            for m in new:
                bubbles += split_bubbles(m.get("text") or "")
            self.store.add_outbox(bubbles)   # also saves last_seq
            log.info("follow-up: %d new Muse message(s) to outbox", len(new))
            await self._maybe_push()

    # -- LINE side: delivery -----------------------------------------------------------
    def _buttons(self, force_fetch: bool = False) -> list[tuple[str, str]]:
        n = len(self.store.outbox)
        if n:
            return [(f"查看結果 ({n})", FETCH_DATA)]
        if force_fetch:
            return [("查看結果", FETCH_DATA)]
        return []

    async def _reply(self, token: str, texts: list[str], force_fetch: bool = False) -> bool:
        msgs = with_quick_reply([text_message(t) for t in texts], self._buttons(force_fetch))
        return await self.line.reply(token, msgs)

    async def _deliver_by_reply(self, token: str, answer: str) -> None:
        bubbles = split_bubbles(answer) or ["（空白回覆）"]
        now, rest = bubbles[:MAX_PER_REPLY], bubbles[MAX_PER_REPLY:]
        self.store.add_outbox(rest, front=True)
        if not await self._reply(token, now):
            self.store.add_outbox(now, front=True)   # token expired: keep it for 查看結果

    def _deliver_late(self, fut: asyncio.Future) -> None:
        if fut.cancelled():
            return
        self.store.add_outbox(split_bubbles(fut.result()) or ["（空白回覆）"])
        self.spawn(self._maybe_push())

    async def _maybe_push(self) -> None:
        owner = self.cfg.owner_user_id
        if not (self.cfg.push_when_done and owner and self.store.outbox):
            return
        if not self.store.can_push(self.cfg.push_daily_limit):
            log.info("push skipped: daily limit reached")
            return
        bubbles = self.store.take_outbox(MAX_PER_REPLY)
        msgs = with_quick_reply([text_message(t) for t in bubbles], self._buttons())
        if await self.line.push(owner, msgs):
            self.store.count_push()
        else:
            self.store.add_outbox(bubbles, front=True)

    # -- LINE side: events -------------------------------------------------------------
    async def on_event(self, ev: dict) -> None:
        if ev.get("mode") == "standby":
            return
        src = ev.get("source") or {}
        if src.get("type") != "user":       # ignore groups and rooms
            return
        uid, token = src.get("userId") or "", ev.get("replyToken")
        owner = self.cfg.owner_user_id

        if not owner:                       # not bound yet: only the binding code is accepted
            await self._try_bind(ev, uid, token)
            return
        if uid != owner:
            log.info("ignored event from a non-owner")
            return
        if not self.store.check_and_mark(ev.get("webhookEventId")):
            return                          # LINE redelivered an event we already handled
        if not token:
            return

        kind = ev.get("type")
        if kind == "follow":
            await self._reply(token, ["你好！我會把你的訊息轉給 Muse。\n\n" + HELP])
        elif kind == "postback":
            data = (ev.get("postback") or {}).get("data")
            if data == FETCH_DATA:
                await self.fetch(token)
            elif data == NEW_DATA:
                await self.new_topic(token)
        elif kind == "message":
            msg = ev.get("message") or {}
            if msg.get("type") != "text":
                await self._reply(token, ["目前只支援文字訊息。"])
            else:
                await self.on_text(ev, token, msg.get("text") or "")

    async def on_text(self, ev: dict, token: str, raw: str) -> None:
        text = raw.strip()
        word = text.lower()
        if not text:
            return
        if word in HELP_WORDS:
            return await self._reply(token, [HELP])
        if word in FETCH_WORDS:
            return await self.fetch(token)
        if word in NEW_WORDS:
            return await self.new_topic(token)
        if word in STATUS_WORDS:
            return await self.status(token, ev)
        await self.ask(ev, token, text)

    async def ask(self, ev: dict, token: str, text: str) -> None:
        turn = Turn(text, asyncio.get_running_loop().create_future())
        ahead = self.queue.qsize() + (1 if self.current else 0)
        self.queue.put_nowait(turn)
        if ahead:
            turn.future.add_done_callback(self._deliver_late)
            await self._reply(token, [f"已收到，前面還有 {ahead} 個任務。完成後按「查看結果」。"],
                              force_fetch=True)
            return

        await self.line.loading(self.cfg.owner_user_id, 60)
        remaining = self._remaining(ev)
        try:
            await asyncio.wait_for(asyncio.shield(turn.future), timeout=remaining)
        except asyncio.TimeoutError:
            pass
        if turn.future.done():
            await self._deliver_by_reply(token, turn.future.result())
            return
        turn.future.add_done_callback(self._deliver_late)
        note = "Muse 還在處理，做完後按「查看結果」。"
        if self.cfg.push_when_done:
            note += "\n（做完也會自動推播給你。）"
        await self._reply(token, [note], force_fetch=True)

    def _remaining(self, ev: dict) -> float:
        """Seconds left to answer with this event's reply token."""
        budget = float(self.cfg.reply_budget)
        ts = ev.get("timestamp")
        if not ts:
            return budget
        left = ts / 1000 + budget - time.time()
        return max(0.0, min(budget, left))

    async def fetch(self, token: str) -> None:
        if self.store.outbox:
            bubbles = self.store.take_outbox(MAX_PER_REPLY)
            if not await self._reply(token, bubbles):
                self.store.add_outbox(bubbles, front=True)
            return
        if self.busy:
            mins = int((time.monotonic() - self.current.started) // 60) if self.current else 0
            waiting = self.queue.qsize()
            msg = f"Muse 還在處理（已經 {mins} 分鐘）。"
            if waiting:
                msg += f"後面還有 {waiting} 個任務在排隊。"
            await self._reply(token, [msg + "稍後再按「查看結果」。"], force_fetch=True)
            return
        await self._reply(token, ["目前沒有新的結果。"])

    async def new_topic(self, token: str) -> None:
        if self.busy:
            await self._reply(token, ["Muse 正在處理上一個任務，做完後再開新話題。"], force_fetch=True)
            return
        try:
            sid = await asyncio.wait_for(self.muse.new_thread(self.cfg.thread_title),
                                         timeout=self.cfg.reply_budget)
        except Exception as e:
            await self._reply(token, [friendly_error(e) if not isinstance(e, asyncio.TimeoutError)
                                      else "⚠️ 開新話題超時，請稍後再試。"])
            return
        s = self.store
        s.thread_id, s.last_seq, s.seq_initialized = sid, 0, True
        s.save()
        await self._reply(token, ["✅ 已開新話題。接下來的訊息會在 Muse 的新側聊裡繼續。"])

    async def status(self, token: str, ev: dict) -> None:
        lines = []
        if self.busy:
            lines.append("Muse 正在處理一個任務，這時先不打擾它檢查連線。")
        else:
            try:
                st = await asyncio.wait_for(self.muse.status(), timeout=max(5.0, self._remaining(ev) - 5))
                lines.append(f"✅ Muse 連線正常（VM {st.get('vm_id', '?')}）")
            except asyncio.TimeoutError:
                lines.append("⚠️ 檢查 Muse 連線超時。")
            except Exception as e:
                lines.append(friendly_error(e))
        lines.append(f"目前話題：{'已建立' if self.store.thread_id else '尚未建立'}")
        lines.append(f"待查看結果：{len(self.store.outbox)} 則")
        if self.cfg.push_when_done:
            self.store.can_push(self.cfg.push_daily_limit)
            lines.append(f"今天推播：{self.store.push_count}/{self.cfg.push_daily_limit}")
        else:
            lines.append("推播：關閉（不占 LINE 額度）")
        await self._reply(token, ["\n".join(lines)])


def create_public_app(cfg: Settings, bridge: Bridge) -> FastAPI:
    """The only app reachable from the internet: POST /callback, nothing else."""
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post("/callback")
    async def callback(request: Request):
        body = await request.body()
        if not cfg.channel_secret:
            return PlainTextResponse("not configured", status_code=503)
        if not verify_signature(cfg.channel_secret, body, request.headers.get("x-line-signature", "")):
            log.warning("rejected a request with a bad signature")
            return PlainTextResponse("bad signature", status_code=401)
        try:
            events = json.loads(body).get("events", [])
        except ValueError:
            return PlainTextResponse("bad body", status_code=400)
        for ev in events:                    # answer LINE at once; work in the background
            bridge.spawn(bridge.on_event(ev))
        return PlainTextResponse("OK")

    return app
