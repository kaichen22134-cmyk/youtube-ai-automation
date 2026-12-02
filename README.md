# YouTube Shorts 30 天雲端試營運

使用 GitHub Actions、Python 標準函式庫及 FFmpeg 製作 1080×1920 直式影片。配音使用 FFmpeg 內建的 Flite，背景和四幕動態示意圖由 Pillow 繪製，FFmpeg 負責轉碼與影音合成，字幕依各段配音長度產生。輸出包含燒錄字幕、MP4 內嵌字幕軌及獨立 SRT。首版使用英文腳本、字幕與合成音，腳本由自行編寫的實作教案組合產生。沒有付費生成式 AI、線上語音服務、第三方影音素材或本機常駐程序。

## 第一階段手動驗收

將變更審查並合併至 GitHub 預設分支後，在 **Actions → YouTube Shorts trial → Run workflow** 選擇 `demo`。不需要 Secrets。工作會執行單元測試，生成兩支原創測試片，驗證解析度、長度、可選字幕、AAC 音訊及完整解碼，最後附上 `shorts-review-*` 成品。下載後播放 `short.mp4`，可檢查畫面、字幕、配音及可讀性。`mock-uploads.json` 記錄模擬私人上傳及成品 SHA-256。

需要在開發環境重現時，可安裝 Python 3.11 以上、Pillow 及支援 Flite、libass、libx264 的 FFmpeg。Ubuntu 可用 `sudo apt-get install ffmpeg fonts-dejavu-core python3-pil`。

```bash
python3 -m unittest discover -s tests -v
python3 -m shorts demo
python3 -m shorts.verify output/animals-01/short.mp4
python3 -m shorts.verify output/scifi-01/short.mp4
```

若變更畫面或影音合成，請額外執行完整渲染回歸測試。它會逐一產出所有教案組合的影片，檢查影音解碼、字幕內容、燒錄字幕與圖解動畫。測試使用暫存目錄，無需 YouTube 憑證。

```bash
python3 -m unittest discover -s tests -p render_regression.py -v
```

## Windows 本機 ComfyUI 動態影片

獨立的本機工具可匯入 API 格式工作流、接收既有分鏡、依序生成及合併，並保留可續跑的佇列與品管結果。安裝、工作流程對照、GitHub 取件及停止操作見[本機 ComfyUI 完整說明](local-comfyui/README.md)。

## 故事型企劃與本機 ComfyUI 介面

這版保留舊教案的 ID，另加入動物、科幻、奇聞、趣味、科技、故事、心理、生活知識與科學類原創故事。素材為本專案繪製的示意圖。故事使用作者撰寫的英文開場、鋪陳、轉折和結尾，涉及虛構的內容會標示。候選影片只供評估題材和流量，腳本不使用候選的文字或影像。

- 維持原搜尋與影片明細預算，每次最多追加一次公開頻道統計查詢，最多查 50 個頻道。隱藏或取不到的訂閱數留空。排序使用發布新近程度、觀測成長、歷史日均、競爭比例、已知頻道規模及尚可製作的原創腳本數。實測與歷史估計分開記錄。
- 正式研究及試營運要求至少一個真實、相關的 YouTube 候選。方法級相符時優先引用，次之為同題材證據，`matched_source_ids` 與 `research_sources` 標示層級。沒有足夠相關的候選或原創庫存時，該題材跳過，當天可能少於兩部。離線 `demo` 使用有出處的背景參考，無 YouTube 市場樣本 ID 或虛構觀看數。
- 每支成功產出的影片會附 `storyboard.json`。四個鏡頭包含英文生成提示、負面提示、鏡頭運動、起始秒數、秒數、口白和逐段字幕。分鏡秒數依實際合成的時間軸計算，片尾包含留白時間。
- `shorts.storyboard.LocalVideoRenderer` 定義未來本機接合的 `submit(shot, workflow_name=...)` 及 `status(prompt_id)`。接合時由本機 adapter 把欄位對映到已驗證的 Wan 2.2 5B 工作流節點，再呼叫本機 ComfyUI 的 `POST /prompt` 與 `GET /history/{prompt_id}`。預設合成目標為 1080×1920、24 fps，此為成品規格，本機生成參數由你已成功使用的工作流決定。RTX 5070 12 GB／RAM 32 GB 的生成耗用未在本階段量測。雲端只輸出介面與 JSON。在 Windows 執行本機工作器時才會呼叫 loopback 上的 ComfyUI，GitHub Actions 的連線和排程設定維持原樣。

在本機驗收兩個不同故事，可使用：

```bash
python3 -m shorts demo --output output/narrative-demo
```

開啟其中的 `report.md`，再到 `animals-01` 與 `scifi-01` 查看影片、`metadata.json`（完整英文腳本）及 `storyboard.json`（英文分鏡）。GitHub Actions 手動 `demo` 的 `shorts-review-*` 也會收錄分鏡。

## 一次性授權與 GitHub Secrets

### 1. 在 Google 建立憑證

1. 在 [Google Cloud Console](https://console.cloud.google.com/) 選擇要使用的專案，開啟 **APIs & Services → Library**，搜尋並啟用 **YouTube Data API v3**。
2. 打開 **Google Auth Platform**，完成 **Branding** 與 **Audience**。若是 External / Testing，在 **Test users** 加入自己的 Google 帳號。這個帳號需要有 YouTube 頻道的上傳權限。
3. 在 **Clients → Create client** 選擇 **Desktop app（桌面應用程式）**。記下 Client ID 和 Client Secret。在 **APIs & Services → Credentials → Create credentials → API key** 另建 API key，並將 API 限制設為 **YouTube Data API v3**。GitHub 標準 runner 的 IP 會變動，請不要填一個固定 IP。
4. 在 [Google Cloud 配額頁](https://console.cloud.google.com/apis/api/youtube.googleapis.com/quotas) 選同一專案，查看你的搜尋和上傳預設額度。外部 OAuth 應用若仍為 Testing，YouTube 權限的 Refresh Token 通常七天後失效。收到授權已失效提示時，重新執行下一步並更新 GitHub Secret。

### 2. 在自己的電腦取得 Refresh Token

1. 安裝 [Python 3.11 或以上](https://www.python.org/downloads/)。在 GitHub 專案頁點 **Code → Download ZIP**，解壓縮，開啟內含 `shorts` 資料夾的目錄。
2. **Windows**：在檔案總管位址列輸入 `powershell` 後按 Enter，接著執行 `py -3 -m shorts.authorize`。**macOS**：打開「終端機」，輸入 `cd ` 後把解壓縮的專案資料夾拖到終端機，按 Enter，再執行 `python3 -m shorts.authorize`。
3. 依提示貼上 Client ID 與 Client Secret。輸入 Client Secret 時畫面會保持空白，貼上後按 Enter。瀏覽器開啟後，選擇要授權的 Google 帳號與 YouTube 頻道。此次授權只要求 **上傳影片**（`youtube.upload`）及 **讀取自己的頻道與影片**（`youtube.readonly`）。
4. 檔案位置會顯示於終端機。用本機文字編輯器開啟該位置的 `refresh-token.txt`，將檔案內容直接複製到下一步的 GitHub Secret，然後刪除該檔案。工具在使用者家目錄內建立私用資料夾，使用隨機回呼埠、PKCE 驗證與一次性 state，終端機和瀏覽器回呼頁面都不會印出權杖。

只在自己信任的個人電腦執行一次性授權。憑證只輸入本機工具與 GitHub Secrets 欄位，禁止貼在聊天、GitHub Issue、PR、指令參數、執行紀錄或程式庫檔案。出現 `redirect_uri_mismatch` 時，請確認選的是 **Desktop app** 類型。之後日常流程由 GitHub Actions 執行。

[Google 桌面 OAuth 與回呼做法](https://developers.google.com/identity/protocols/oauth2/native-app) · [Google 更新權杖有效期](https://developers.google.com/identity/protocols/oauth2#expiration)

### 3. 在 GitHub 安全地存放憑證

用有儲存庫管理權限的帳號進入 **Settings → Secrets and variables → Actions → Secrets → New repository secret**。逐一填寫表中的名稱，將對應資料貼到 **Secret** 欄後儲存。GitHub 內建的 `GITHUB_TOKEN` 由平台提供，工作流程僅授予 `contents: read`、`actions: read` 以讀取原始碼與成品。

| Secret | 貼上的值 | 必要模式 |
| --- | --- | --- |
| `YOUTUBE_API_KEY` | Google Cloud 建立的 YouTube Data API v3 API key | `research`、`trial` |
| `YOUTUBE_CLIENT_ID` | Desktop app 的 OAuth Client ID | `trial` |
| `YOUTUBE_CLIENT_SECRET` | 同一個 Desktop app 的 OAuth Client Secret | `trial` |
| `YOUTUBE_REFRESH_TOKEN` | 本機工具取得的 Refresh Token | `trial` |

### 4. 在 GitHub Actions 手動執行

合併到預設分支後，在 GitHub 點 **Actions → YouTube Shorts trial → Run workflow**，分支選 `main`。執行者需有儲存庫寫入權限。選好模式後點綠色 **Run workflow**；執行結束後，點進這筆執行紀錄，在下方 **Artifacts** 下載 `shorts-review-*`，解壓後開啟 `short.mp4`，即可看到燒錄字幕及聽到配音。

| 模式 | 要選什麼 | 執行結果 |
| --- | --- | --- |
| `demo` | 保留兩個勾選欄空白，無需 Secrets | 兩部離線影片與模擬上傳 |
| `research` | 保留兩個勾選欄空白，先設定 API key | 真實搜尋資料、兩部影片與模擬上傳 |
| `trial` | 勾選 `confirm_private`，先設定全部 Secrets 並確認免費條件 | 每個台北日期最多兩次私人上傳。完成後至 YouTube Studio 確認頻道及私人狀態 |

工作流程預設只有手動觸發。跨過第 30 天後再次手動執行 `trial` 會更新成效及結案報告，沒有新影片會上傳。

### 5. YouTube API 合規審查與公開限制

Google 規定，自 **2020 年 7 月 28 日後**建立且未通過審查的 API 專案，透過 `videos.insert` 上傳的影片限制為私人。OAuth 同意畫面驗證與 YouTube API 合規審查是各自獨立的程序。這個專案每次都明確指定私人，成功的私人上傳只能驗證授權與上傳，無法證實審查結果。

1. 以專案管理者身分開啟 **Google Cloud Console**，選擇目前 GitHub Secrets 所屬的 Google Cloud 專案。在 **IAM 與管理 → 設定** 記下專案編號，確認已啟用 YouTube Data API v3。
2. 查看管理者信箱是否已有 YouTube API Services 的審查結果。若需申請，開啟 **YouTube API Services 合規審查與配額指南**，由其中的 **YouTube API Services – Audit and Quota Extension Form** 進入官方表單。使用同一個 Cloud 專案編號，依表單選擇適用的審查用途。 [官方指南](https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits)
3. 在表單說明使用情境、頻道操作方式、請求量、OAuth 撤銷流程、資料來源及保存期限。準備不含憑證的畫面或示範，讓審查人員看到授權、私人上傳與成品刪除流程。也說明如何以公開統計進行內部選題，請審查人員確認所用的內部推估符合適用政策。
4. 在收到 Google 的審查結果、確認限制解除，以及頻道擁有者核准公開政策之前，維持私人上傳。未來若要自動公開，仍需另外審查程式與發布流程。 [YouTube 上傳政策](https://developers.google.com/youtube/v3/docs/videos/insert) · [YouTube API 開發者政策](https://developers.google.com/youtube/terms/developer-policies)

## 題材、紀錄與 30 天報告

- 先搜尋近 14 日候選，各取最多 45 筆，分別依觀看與發布時間排序，兩次都沒有關鍵字或類別限制。另輪替五組教案補充搜尋，每組最多 17 筆，維持每次最多七次 `search.list`。US／英文偏好為抽樣設定。API 提供時長，無法驗證直式 Shorts 身分；最多 180 秒的公開影片均列為候選。
- 用標題及有限的公開描述文字比對主題與用途兩組概念，包含同義詞，並記錄匹配依據，正式候選以影片 ID 去重。每個頻道以最新的相關候選投一票，少於五個有效頻道會降權並限制單一爆紅影片的影響。歷史平均是發布以來的估計，實測使用同一影片至少兩次可比觀看數的首尾差除以間隔，列出觀測次數。跨日最多續追 25 支影片，即使當天搜尋結果未再次出現。實測樣本至少三個才影響排序。競爭比例是樣本中估計每日觀看達 1,000 的頻道比例。
- 原教案 96 個及新增九個故事型企劃。每天最多選兩個不同題材，優先挑選與影片樣本相關且較少使用的原創方法。不合適的樣本不會生成仿作。資料不足且無相關來源時，該題材跳過。分數只用於內部排序，不能當成流量預測。
- `report.md` 為繁體中文，列出成本條件、最多五筆每題材候選、選題理由、品管及上傳狀態。完整候選保留在 `research.json`。當日未產片時，報告仍顯示跳過原因。若免費檢查未通過，可在 Actions 的 Summary 看報告。
- 私人試營運以既有帳本的台北起始日計算。第 1 至 30 天可產片，漏跑日期不會補發。第 31 天起可以手動拉取統計與結案報告。私人流量與市場資料各自解讀，未回傳的數值顯示「—」。
- `shorts-trend-*` 是每天的公開研究資料與最近七天、最多八次觀測的滾動快照，成品保留 7 天。一開始可沿用上一版的單次快照，未滿兩次時不填實測成長。完整研究檔仍遵守成品上限。試營運帳本另保留每日題材評分、樣本數與競爭數摘要至結案。
- `shorts-state-*` 為試營運帳本，流程依最新版本恢復，預設保留 35 天，每份上限 256 KiB。`shorts-review-*` 含影片、研究資料及報告，預設保留 3 天，每批上限 4 MiB。妥善保存最新帳本與結案報告。若帳本遺失，先還原經確認的備份再續跑。GitHub Actions 成品可由有該儲存庫讀取權限的人取得，需限制檢視者時使用私人儲存庫。

## 觀看時間、排程與緊急停止

**觀看時間。** 這個免費工作流程只在已確認為公開的儲存庫執行，會繼續收集現有 Data API 的觀看、按讚和留言。私人頻道的觀看時間 Analytics 不會在公開儲存庫執行。

**每日排程。** PR 合併到預設分支後，GitHub 將在台北時間每天 **09:00**（UTC 01:00）觸發。工作開始前仍需要免費條件確認及啟用變數：

1. 用 GitHub 帳號確認這個專案仍使用公開儲存庫和標準 Linux runner。到 Billing 核對共用儲存用量與適用的超額停用設定，再到 Google Cloud Console 核對 YouTube Data API 的免費配額及剩餘量。
2. 到 **Settings → Secrets and variables → Actions → Variables** 新增 `SHORTS_FREE_CONFIRMED_UNTIL`，值填已確認有效的最後一個台北日期（`YYYY-MM-DD`，至多比當天晚 30 日）。工作流程無權查詢帳號帳單或 Google 即時餘額，此值表示管理者已核對。評估不足、逾期或服務限制時停止，無需購買額度。
3. 要正式啟用時，再透過審查解除兩行 cron 註解，並設定 `SHORTS_SCHEDULE_ENABLED=true`。GitHub 排程可能延遲。找不到原始帳本時會停止，工作流程已移除初始化選項。第 30 天後只做結案統計，同日重跑及漏跑均不補發。
4. 在 Actions 的 **Summary** 看各步驟結果。產片日的 `shorts-review-*` 包含研究報告、影片、字幕、描述與標籤、`upload-results.json` 和 `run-status.json`。摘要仍會顯示免費檢查失敗，即使當天沒有成品。

**看到 `Reserved 0` 時。** 到執行紀錄的 **Prepare videos and reserve upload IDs** 看原因、今日已確認上傳、已占名額、剩餘可用名額和下一個可上傳時間。`report.md` 也會顯示這些欄位。每日以台北午夜（UTC 16:00）重新計算，保留中與待核對的影片也占名額。同日已有批次就不會補發。跨過午夜的舊批次會停止傳送尚未開始的影片。若明天仍在 30 天試營運內，可在台北時間 00:00 後手動執行 `trial`，勾選 `confirm_private`。

**緊急停止。** 設定 Repository Variable `SHORTS_EMERGENCY_STOP=true` 會阻擋新的私人試營運請求。若這時已經有工作在跑，請到 **Actions → 執行紀錄 → Cancel workflow** 取消；若影片已傳到 YouTube，請在 Studio 核對。保留最新的試營運帳本供後續核對。

## 影片品管與免費素材

影片開頭以問題、比較或動作示範引入，內文用移動圖解和分段英語配音呈現。字幕每段最多兩行，依語音片段的實際長度定時，避免照字數平均切整片。動畫與圖形由程式繪製，未使用第三方圖像、影片、音樂或人物聲音。

- `quality.json` 記錄每支成品的結果。上傳預約前會完整解碼影音，驗證前兩秒鉤子、內嵌字幕與腳本、字幕安全寬度和閱讀速度、音軌與字幕區間、黑畫面、無聲片段，以及採樣畫格的燒錄字幕和圖解變化。失敗會停止預約，正式傳送前也會檢查品管紀錄。自動檢查無法評估語意、敘事品味或觀眾接受度。
- **Flite 與 DejaVu** 目前用於離線製片。應保留原始套件、聲音資料和字型的授權聲明，依其再散布條款處理；原創畫面無需取得素材庫授權。合成語音仍可能有不自然的重音或停頓。 [Flite 授權](https://github.com/festvox/flite/blob/master/COPYING) · [Flite SLT 聲音資料授權](https://github.com/festvox/flite/tree/master/voices) · [DejaVu 授權](https://dejavu-fonts.github.io/License.html)
- **Piper** 可在本機或 GitHub runner 執行，可評估取代 Flite。商用前需分開核對程式授權與每個聲音模型的 `MODEL_CARD`、資料集聲音使用條款及署名要求；目前沒有安裝或使用第三方模型。 [Piper 專案](https://github.com/OHF-Voice/piper1-gpl) · [聲音模型授權說明](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/VOICES.md)
- **CC0 素材庫** 可作備選，採用時保存來源網址和逐項授權紀錄，並核對商標與肖像權。目前使用自行繪製素材。雲端 TTS 免費級可能要求開啟帳單或有用量限制，這次維持離線合成。 [CC0 說明](https://creativecommons.org/publicdomain/zero/1.0/)

## 免費額度與限制

- GitHub 標準 runner 在公開儲存庫免費。查核 GitHub 官方文件後，GitHub Free 私人儲存庫的方案內額度為每月 **500 MB Actions artifact 儲存空間**。執行用量表以 **US$12** 免費額度表達時，標準 Linux 依 **US$0.006／分鐘** 計，相當於 **2,000 Linux 分鐘**。額度與帳號或組織其他工作共用，以帳單頁面顯示為準。[GitHub Actions 計費與額度](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [runner 費率](https://docs.github.com/en/billing/reference/actions-runner-pricing)
- 執行前會確認公開儲存庫、免費條件確認期限，以及 100 MiB 專案內成品門檻（預留 5 MiB）。本工作每次上限 15 分鐘，30 次產片加 1 次報告的保守上界為 **465 Linux 分鐘**，另計手動測試與重跑。新版單支樣片小於 0.6 MB。成品上傳前會計算此儲存庫內尚未過期的成品總量，預計超過 100 MiB 時略過預覽成品；試營運帳本仍另外儲存。此檢查只涵蓋這個儲存庫與 GitHub API 的儲存快照。為維持零額外成本，確認帳號尚有可用額度，並在 GitHub 帳單設定啟用適用的用量超額停止政策。GitHub 排程可能延遲，只在預設分支執行，公開儲存庫 60 天無活動可能停用排程。[GitHub Actions 限制](https://docs.github.com/en/actions/reference/limits) · [事件與排程限制](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- 產片日一般執行七次 `search.list`、最多四次取得搜尋結果的 `videos.list`，以及最多兩次 `videos.insert`；另有頻道、核對及統計請求。啟用 Analytics 後，每次至多另外兩筆 Analytics 查詢（每批最多 50 支，免重試）。暫時錯誤重試、手動執行和其他應用會增加 API 用量。Google 專案適用的配額以 Google Cloud Console 為準，無需購買服務或啟用付費生成 API。YouTube 未通過審查的部分 API 專案有上傳隱私限制，本流程固定使用私人。私人影片成效只供流程試營運參考。[YouTube 配額表](https://developers.google.com/youtube/v3/determine_quota_cost) · [YouTube 上傳 API](https://developers.google.com/youtube/v3/docs/videos/insert)
