# line-muse-bridge（台灣繁體中文化版）

> 本專案為 [fmrib00/line-muse-bridge](https://github.com/fmrib00/line-muse-bridge) v0.3.0 的台灣繁體中文化版本：介面、訊息與文件改為台灣繁體中文用語，功能與上游相同。MIT 授權（見 LICENSE）。這是非官方工具，Muse 端透過社群工具 muse-cli 逆向內部協定連線，可能違反 Muse 服務條款、帳號可能被停用，風險由使用者自行承擔（詳見下方警告）。

在 LINE 裡和你自己的 Muse 對話：在 LINE 傳訊息給你的官方帳號，訊息會送進你的 Muse，Muse 的回答傳回 LINE，同一個話題可以連續追問。

```
你的 LINE ⇄ LINE 官方帳號 ⇄ (通道或你的網域) ⇄ 你電腦上的橋接程式 ⇄ muse-cli ⇄ 你的 Muse
```

> [!WARNING]
> **這是非官方工具，只適合個人自用。**
> - Muse 沒有公開 API。本專案透過社群工具 [muse-cli](https://github.com/nikships/muse-cli) 連接 Muse，muse-cli 逆向了 Muse 網頁版的內部協定。
>   Muse 的補充服務條款禁止逆向工程，**使用本專案可能導致你的 Muse 帳號被停用，風險由你自己承擔。**
> - 內部協定隨時可能改版，改版後本工具就會失效，不會有任何預告。
> - Muse 連接著你的信箱、行事曆等私人資料。本程式只接受綁定的那一個 LINE 帳號，不要拿來讓別人使用或做對外客服。
>
> 本專案與 Meta、Muse、LINE、Cloudflare 都沒有關係。

## 效果

![訊息流程：你的 LINE → LINE 官方帳號 → 公開 HTTPS 通道 → 你電腦上的橋接程式 → Muse](docs/images/flow.svg)

在 LINE 裡綁定、開新話題、提問；Muse 想得久時先回「處理中」，按「查看結果」取回答案。同一段對話在 Muse App 裡出現在名為「LINE」的側聊中。

## 說明頁 PWA

繁體中文說明頁（可安裝到手機桌面）：https://ccwu0918.github.io/line-muse-bridge-zh-tw/

說明頁只介紹安裝與風險；橋接程式本體在自己的電腦上執行，設定頁只在本機存取，憑證不要貼進任何公開頁面。

## 安裝（Windows）

**需要準備**
- 一個 LINE 官方帳號（[申請](https://entry.line.biz/)免費）
- 一台保持開機、不會睡眠的 Windows 10/11 電腦
- 能在瀏覽器登入 [muse.ai](https://muse.ai/) 的 Muse 帳號

**步驟**

1. 在本頁上方按 **Code → Download ZIP** 下載並解壓，**連按兩下 `install.cmd`**。
   如果 Windows 顯示「已保護你的電腦」，按「更多資訊 → 仍要執行」。
   也可以不下載，直接在 PowerShell 執行這一行（更新時再執行一次即可）：
   ```powershell
   irm https://raw.githubusercontent.com/ccwu0918/line-muse-bridge-zh-tw/main/scripts/windows/install.ps1 | iex
   ```
   安裝程式會自動：安裝 Python（如果沒有）、安裝需要的套件、設定開機自動啟動、在桌面放一個「LINE-Muse Setup」捷徑，最後開啟設定網頁。不需要系統管理員許可權。
2. 在開啟的設定網頁裡，按順序完成四步：

| 步驟 | 你要做的 |
|---|---|
| ① LINE 官方帳號 | 貼上 **Channel secret** 和 **Channel access token**（[怎麼取得](#取得-line-的-channel-secret-和-access-token)） |
| ② Muse 登入 | 從瀏覽器複製 Muse 的 `hatch_sess` cookie 貼上（[怎麼取得](#取得-muse-的-cookie)） |
| ③ 連線方式 | 選「自動」再按「連線」。程式會自動設定並測試 LINE 的 webhook |
| ④ 綁定你的 LINE | 用手機 LINE 加官方帳號為好友，按「產生驗證碼」，把 6 位數驗證碼傳給官方帳號 |

四步都顯示「完成」就可以用了。設定網頁之後隨時可以從桌面捷徑開啟（網址 `http://127.0.0.1:8765/`，只有這台電腦能開啟）。

**另外兩個開關要在 LINE 後台手動設定**（LINE 沒有提供 API）：
- [LINE Official Account Manager](https://manager.line.biz/) →「設定 → 回應設定」：**自動回應訊息**關閉，**Webhook** 開啟。否則你會多收到一則自動回覆。
- [LINE Developers 主控台](https://developers.line.biz/console/) → 你的 channel →「Messaging API」分頁 → Webhook settings：**Use webhook** 開啟。這個開關要等 Webhook URL 填好後才會出現；第 ③ 步會自動填好，如果還是空的，按 Edit 手動填入設定網頁顯示的網址再加上 `/callback`。

### 取得 LINE 的 Channel secret 和 access token

1. 如果還沒開啟 Messaging API：在 [LINE Official Account Manager](https://manager.line.biz/) 選你的帳號 → 右上角「設定」→ 左側「Messaging API」→「啟用 Messaging API」，按提示選擇或建立一個 Provider。
2. 開啟 [LINE Developers 主控台](https://developers.line.biz/console/)，點選 Provider，再點你的官方帳號 channel。
3. **Channel secret**：在「Basic settings」分頁往下找。
4. **Channel access token**：在「Messaging API」分頁的最下面，按「Issue」產生（long-lived）。

### 取得 Muse 的 cookie

1. 用電腦瀏覽器（Chrome、Edge 都可以）開啟 [muse.ai](https://muse.ai/)，確認已經登入。不要用無痕視窗。
2. 按 **F12** 開啟開發者工具 → 上方「**Application**」（應用程式）→ 左側「Storage → **Cookies** → `https://muse.ai`」。
3. 找到名為 **`hatch_sess`** 的那一行，連按兩下 Value 那一格，全選並複製。
4. 貼到設定網頁第 ② 步，按「儲存並檢查」。

這個 cookie 就是你的 Muse 登入，**只貼在設定網頁裡，不要傳給任何人**。它過一段時間會失效，屆時 LINE 會提示「登入已過期」，照同樣步驟重貼一次即可。

## 在 LINE 裡怎麼用

| 輸入 | 作用 |
|---|---|
| 任意文字 | 送給 Muse，回答傳回來；同一個話題可以連續追問 |
| `查看結果`（或按按鈕） | 取回已經做完的回答 |
| `/new` | 開一個新話題（Muse 新側聊） |
| `/status` | 檢查 Muse 連線和待看結果 |
| `/help` | 顯示說明 |

所有對話都在 Muse 裡一個叫「LINE」的側聊中，開啟 Muse App 也看得到。目前只支援文字，Muse 產生的圖片和檔案請到 Muse App 查看。Muse 回答裡的 Markdown 格式（粗體、標題、連結）會轉成純文字，因為 LINE 不支援。

### 不占 LINE 推播額度

LINE 免費方案每月只有 200 則推播（push），但回覆（reply）是免費的。本程式預設只用回覆：
- Muse 在約 45 秒內回完 → 直接回復給你。
- Muse 想得比較久 → 先回「處理中」，做完後你按「查看結果」按鈕拿回答（也是回覆，不計費）。
- 想要做完時主動通知你，可以在設定網頁的「選項」開啟推播，並限制每天的次數。

## 三種連線方式

LINE 的 webhook 必須是公開的 HTTPS 網址（憑證要由公開的憑證機構簽發），所以需要用下面其中一種方式讓 LINE 連到你的電腦：

| 方式 | 需要什麼 | 說明 |
|---|---|---|
| **自動**（推薦） | 什麼都不用 | 使用 Cloudflare 免費的快速通道。網址是隨機的 `*.trycloudflare.com`，每次重啟都會變，程式會自動更新到 LINE。 |
| **我自己的 Cloudflare 通道** | 託管在 Cloudflare 的網域 | 網址固定。在 Cloudflare Zero Trust → Networks → Tunnels 建立通道，Public hostname 的服務填 `http://localhost:8000`。通道頁面「Install and run a connector」選 Windows，複製指令裡 `service install` 後面那一長串（`eyJ` 開頭）就是權杖，**指令本身不用執行**。把權杖和網址填進設定網頁。 |
| **我有網域和連接埠轉發** | 網域（免費 DDNS 也可以）、公網 IP、路由器連接埠轉發 | 不依賴 Cloudflare。網域指向你的公網 IP，路由器把 80 和 443 轉發到這台電腦，程式會用 [Caddy](https://caddyserver.com/) 自動申請和續期 HTTPS 憑證。第一次啟動時 Windows 防火牆會詢問是否允許 Caddy，要選允許。如果你的網路是共用 IP（CGNAT），這個方式無法使用。 |

cloudflared 和 Caddy 第一次使用時會自動從官方網站下載，放在程式的 `data\bin` 資料夾裡。

## 更新與解除安裝

- **更新**：下載新版本，再連按兩下一次 `install.cmd`。你的設定會保留。
- **解除安裝**：在 PowerShell 執行：

```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\LineMuseBridge\scripts\windows\uninstall.ps1"
```

  設定會保留在 `%LOCALAPPDATA%\LineMuseBridge\data`。加上 `-Purge` 會連設定一起刪除。muse-cli 的登入資訊在 `%USERPROFILE%\.config\muse-cli`，不需要時可以自己刪除。

## 常見問題

| 現象 | 處理 |
|---|---|
| LINE 沒反應 | 開啟設定網頁，看哪一步不是「完成」，按提示處理。記錄檔在 `%LOCALAPPDATA%\LineMuseBridge\data\bridge.log` |
| 回覆「登入已過期」 | 按[取得 Muse 的 cookie](#取得-muse-的-cookie)重新複製 `hatch_sess`，貼到設定網頁第 ② 步 |
| 收到兩個回答 | LINE 後台的「自動回應訊息」沒關 |
| 設定網頁顯示 `forbidden origin` | 把提示裡括號中的內容和位址列網址貼到 Issue。可能是瀏覽器擴充套件改寫了請求，可以先換一個瀏覽器或無擴充套件的視窗開啟設定網頁 |
| 簡單問題也總是「處理中」 | Muse 回答本身要比較久（它會先查資料或用工具），按「查看結果」即可。等待時間可在 `.env` 用 `REPLY_BUDGET` 調整（最多約 55 秒） |
| 想換一個 LINE 帳號使用 | 在設定網頁按「解除綁定」，再用新帳號綁定 |

## 安全說明

- 只有綁定的 LINE 帳號能使用。綁定要用設定網頁上的一次性驗證碼（10 分鐘有效，猜錯 5 次就作廢）。
- 每個 webhook 請求都會驗證 LINE 簽名（`x-line-signature`）。
- 外網只能訪問 `/callback`。設定網頁只監聽 `127.0.0.1`，並且拒絕來自其他網站的請求。
- LINE 權杖儲存在 `data\settings.json`，Muse 登入在 `%USERPROFILE%\.config\muse-cli\cookies.txt`。這兩個檔案等於你的帳號，不要分享。
- 記錄檔只記錄事件型別和錯誤，不記錄訊息內容。

## 其他系統（macOS / Linux）

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m bridge
```

程式會開啟設定網頁，步驟與 Windows 相同。開機自動啟動需要自己設定（例如 macOS 的 launchd、Linux 的 systemd user service）。

## 進階設定

所有設定都可以用環境變數（或專案資料夾裡的 `.env` 檔案）指定，環境變數會覆蓋設定網頁的內容。參考 `.env.example`。

## 開發

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

測試使用假的 LINE、假的 cloudflared 和假的 muse-cli，不會連線真的服務。

| 檔案 | 作用 |
|---|---|
| `bridge/app.py` | 對話邏輯：排隊、免費回覆與「查看結果」、綁定、`/callback` |
| `bridge/service.py` | 把各部分接起來，自動設定和測試 LINE webhook |
| `bridge/admin.py`、`bridge/static/setup.html` | 設定網頁 |
| `bridge/connector.py` | 三種連線方式（cloudflared / Caddy） |
| `bridge/muse.py` | 呼叫 muse-cli |
| `scripts/windows/install.ps1` | Windows 安裝程式 |

## 參考

- [LINE Messaging API reference](https://developers.line.biz/en/reference/messaging-api/)、[計費](https://developers.line.biz/en/docs/messaging-api/pricing/)、[webhook 的 SSL/TLS 要求](https://developers.line.biz/en/docs/messaging-api/ssl-tls-spec-of-the-webhook-source/)
- [Cloudflare Quick Tunnels](https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/do-more-with-tunnels/trycloudflare/)
- [muse-cli](https://github.com/nikships/muse-cli)（MIT）
- [Muse 串接 LINE 技術方案（WonderAgent）](https://wonderagent.tw/tech/muse-line-integration/)

## License

MIT
