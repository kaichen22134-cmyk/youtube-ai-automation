# YouTube Shorts 30 天雲端試營運

使用 GitHub Actions、Python 標準函式庫及 FFmpeg 製作 1080×1920 直式影片。配音使用 FFmpeg 內建的 Flite，背景和四幕動態示意圖由 Pillow 繪製，FFmpeg 負責轉碼與影音合成，字幕依各段配音長度產生。輸出包含燒錄字幕、MP4 內嵌字幕軌及獨立 SRT。首版使用英文腳本、字幕與合成音，腳本由自行編寫的實作教案組合產生。沒有付費生成式 AI、線上語音服務、第三方影音素材或本機常駐程序。

## 第一階段手動驗收

將變更審查並合併至 GitHub 預設分支後，在 **Actions → YouTube Shorts trial → Run workflow** 選擇 `demo`。不需要 Secrets。工作會執行單元測試，生成兩支原創測試片，驗證解析度、長度、可選字幕、AAC 音訊及完整解碼，最後附上 `shorts-review-*` 成品。下載後播放 `short.mp4`，可檢查畫面、字幕、配音及可讀性。`mock-uploads.json` 記錄模擬私人上傳及成品 SHA-256。

需要在開發環境重現時，可安裝 Python 3.11 以上、Pillow 及支援 Flite、libass、libx264 的 FFmpeg。Ubuntu 可用 `sudo apt-get install ffmpeg fonts-dejavu-core python3-pil`。

```bash
python3 -m unittest discover -s tests -v
python3 -m shorts demo
python3 -m shorts.verify output/focus-01/short.mp4
python3 -m shorts.verify output/photography-01/short.mp4
```

若變更畫面或影音合成，請額外執行完整渲染回歸測試。它會逐一產出所有教案組合的影片，檢查影音解碼、字幕內容、燒錄字幕與圖解動畫。測試使用暫存目錄，無需 YouTube 憑證。

```bash
python3 -m unittest discover -s tests -p render_regression.py -v
```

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

- 先搜尋近 14 日最多 50 筆，不帶題材關鍵字或類別篩選，再取六組既有教案的補充樣本，每組最多 20 筆。另以 `videos.list` 取得真實觀看數、發布時間、長度及來源。YouTube Data API 的 `videoDuration=short` 是長度篩選。再以 180 秒上限縮小候選，但資料無法可靠判定是否真為直式 Shorts，因此 `research.json` 的結果一律視為候選樣本。流程只讀取統計與中繼資料。
- 同一候選相隔 6 小時至 7 天取得兩次觀看數時，以差值除以時間得到觀測期間的日成長。缺少可比的前次觀測時，用發布以來的觀看速度作為估計，並以樣本中估計每日觀看至少 1,000 的筆數代表競爭程度。兩種值各自記錄在 `research.json`。只用於內部選題；缺少可比資料時不會填入虛構值。
- 選題回饋採同一影片上架後第 2 至 4 天的有效資料，將觀看及互動加入有限幅度的加分。可讀到平均觀看時間時也納入。私人流量、樣本不足、統計延遲和 0 觀看都會影響可比較性。
- 目前有十類共 96 個原創教案組合。不限題材的候選保留在 `Open discovery`，並附 YouTube 類別分布。可對應到原創教案的候選才參與該題材排名。每天最多選兩個不同題材，保留既有腳本 ID 去重，產生英文影片、標題、描述和標籤。沒有對應樣本時才使用教案備案，影片中繼資料會標示 `editorial_fallback`。
- 私人試營運以首次成功儲存狀態的台北日期起算。第 1 至 30 天可產片，漏跑日期不會補發，第 31 天起可手動拉取最後一份統計並生成結案報告。查看該次執行的 `shorts-review-*` 內的 `report.md`。報告列出試營運天數、私人影片數、待核對項目、最新觀看／按讚／留言及題材分析。API 未回傳欄位會顯示「—」。
- 流程按頻道、試營運 UUID、腳本 ID 與成品雜湊追蹤，每次上傳先儲存 checkpoint。讀取類 API 遇到暫時錯誤會有限次退避重試。影音傳輸的結果若因連線中斷無法確認，當天的保留名額仍有效，重跑時不會重送該批。後續執行會讀取頻道最近 50 支影片，依描述中的試營運識別碼核對待處理項目。若仍待核對，請在 YouTube Studio 檢查同一識別碼及頻道狀態。
- `shorts-trend-*` 是供下次比對的公開候選觀看數快照，最多保留 7 天。
- `shorts-state-*` 為試營運帳本，流程依最新版本恢復，預設保留 35 天，每份上限 256 KiB。`shorts-review-*` 含影片、研究資料及報告，預設保留 3 天，每批上限 4 MiB。妥善保存最新帳本與結案報告。若帳本遺失，先還原經確認的備份再續跑。GitHub Actions 成品可由有該儲存庫讀取權限的人取得，需限制檢視者時使用私人儲存庫。

## 觀看時間、排程與緊急停止

**觀看時間。** 這個免費工作流程只在已確認為公開的儲存庫執行，會繼續收集現有 Data API 的觀看、按讚和留言。私人頻道的觀看時間 Analytics 不會在公開儲存庫執行。

**排程準備完成，預設關閉。** 台北時間每天 **09:00**（UTC 01:00），目前 cron 是註解。審查 PR 並確認免費條件後：

1. 用 GitHub 帳號確認這個專案仍使用公開儲存庫和標準 Linux runner。到 Billing 核對共用儲存用量與適用的超額停用設定，再到 Google Cloud Console 核對 YouTube Data API 的免費配額及剩餘量。
2. 到 **Settings → Secrets and variables → Actions → Variables** 新增 `SHORTS_FREE_CONFIRMED_UNTIL`，值填已確認有效的最後一個台北日期（`YYYY-MM-DD`，至多比當天晚 30 日）。工作流程無權查詢帳號帳單或 Google 即時餘額，此值表示管理者已核對。評估不足、逾期或服務限制時停止，無需購買額度。
3. 要正式啟用時，再透過審查解除兩行 cron 註解，並設定 `SHORTS_SCHEDULE_ENABLED=true`。GitHub 排程可能延遲。找不到原始帳本時會停止，工作流程已移除初始化選項。第 30 天後只做結案統計，同日重跑及漏跑均不補發。
4. 在 Actions 的 **Summary** 看各步驟結果。產片日的 `shorts-review-*` 包含研究報告、影片、字幕、描述與標籤、`upload-results.json` 和 `run-status.json`。摘要仍會顯示免費檢查失敗，即使當天沒有成品。

**看到 `Reserved 0` 時。** 到執行紀錄的 **Prepare videos and reserve upload IDs** 看原因、今日已確認上傳、已占名額、剩餘可用名額和下一個可上傳時間。`report.md` 也會顯示這些欄位。每日以台北午夜（UTC 16:00）重新計算，保留中與待核對的影片也占名額。同日已有批次就不會補發。跨過午夜的舊批次會停止傳送尚未開始的影片。若明天仍在 30 天試營運內，可在台北時間 00:00 後手動執行 `trial`，勾選 `confirm_private`。

**緊急停止。** 設定 Repository Variable `SHORTS_EMERGENCY_STOP=true` 會阻擋新的私人試營運請求。若這時已經有工作在跑，請到 **Actions → 執行紀錄 → Cancel workflow** 取消；若影片已傳到 YouTube，請在 Studio 核對。保留最新的試營運帳本供後續核對。

## 影片素材與免費語音評估

畫面使用程式自行繪製的圖形、圖解、移動物件與場景轉場，無外部影片、圖片或音樂。英文口白從短鉤子開始，控制開頭兩秒內完成短鉤子，分段調速、縮短字幕行並做音量正規化，燒錄第一幕的重點字幕。Flite 在 GitHub runner 內運行，音色仍為合成語音，沒有按字數收費的外部請求。 [Flite 授權](https://github.com/festvox/flite/blob/master/COPYING) · [DejaVu 字型授權](https://dejavu-fonts.github.io/License.html)

- **Azure Speech F0** 有免費用量，實際可用的聲音、區域、產品條款和資源類型要以帳戶頁面為準。需要另建雲端資源並確認 F0，可評估音質但本版未接入。 [Azure Speech 價格](https://azure.microsoft.com/pricing/details/speech/)
- **Google Cloud Text-to-Speech** 有方案內免費用量，服務需啟用帳單，超出範圍可能付費。本版不啟用這個服務。 [Google 語音定價](https://cloud.google.com/text-to-speech/pricing)

## 免費額度與限制

- GitHub 標準 runner 在公開儲存庫免費。查核 GitHub 官方文件後，GitHub Free 私人儲存庫的方案內額度為每月 **500 MB Actions artifact 儲存空間**。執行用量表以 **US$12** 免費額度表達時，標準 Linux 依 **US$0.006／分鐘** 計，相當於 **2,000 Linux 分鐘**。額度與帳號或組織其他工作共用，以帳單頁面顯示為準。[GitHub Actions 計費與額度](https://docs.github.com/en/billing/concepts/product-billing/github-actions) · [runner 費率](https://docs.github.com/en/billing/reference/actions-runner-pricing)
- 執行前會確認公開儲存庫、免費條件確認期限，以及 100 MiB 專案內成品門檻（預留 5 MiB）。本工作每次上限 15 分鐘，30 次產片加 1 次報告的保守上界為 **465 Linux 分鐘**，另計手動測試與重跑。新版單支樣片小於 0.6 MB。成品上傳前會計算此儲存庫內尚未過期的成品總量，預計超過 100 MiB 時略過預覽成品；試營運帳本仍另外儲存。此檢查只涵蓋這個儲存庫與 GitHub API 的儲存快照。為維持零額外成本，確認帳號尚有可用額度，並在 GitHub 帳單設定啟用適用的用量超額停止政策。GitHub 排程可能延遲，只在預設分支執行，公開儲存庫 60 天無活動可能停用排程。[GitHub Actions 限制](https://docs.github.com/en/actions/reference/limits) · [事件與排程限制](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)
- 產片日一般執行七次 `search.list`、最多四次取得搜尋結果的 `videos.list`，以及最多兩次 `videos.insert`；另有頻道、核對及統計請求。啟用 Analytics 後，每次至多另外兩筆 Analytics 查詢（每批最多 50 支，免重試）。暫時錯誤重試、手動執行和其他應用會增加 API 用量。Google 專案適用的配額以 Google Cloud Console 為準，無需購買服務或啟用付費生成 API。YouTube 未通過審查的部分 API 專案有上傳隱私限制，本流程固定使用私人。私人影片成效只供流程試營運參考。[YouTube 配額表](https://developers.google.com/youtube/v3/determine_quota_cost) · [YouTube 上傳 API](https://developers.google.com/youtube/v3/docs/videos/insert)
