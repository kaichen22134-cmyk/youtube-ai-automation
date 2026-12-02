# Windows 11 本機 ComfyUI 短片工作器

這是獨立的本機生成工具。它從既有 `storyboard.json` 排隊，將工作交給已啟動的 ComfyUI Desktop，再用 FFmpeg 合成。成品留在電腦上，沒有 YouTube 上傳端點。現行 GitHub Actions、30 天帳本與每日私人上傳流程由原流程繼續管理。

## 1. 安裝與準備檔案

| 檔案或工具 | 存放位置與用途 |
| --- | --- |
| [專案 ZIP](https://github.com/kaichen22134-cmyk/youtube-ai-automation) | 合併後從 GitHub **Code → Download ZIP**，解壓到自己的資料夾，例如 `C:\Shorts\youtube-ai-automation` |
| [Python 3.11 或以上](https://www.python.org/downloads/windows/) | 安裝 Windows 版，確認 `py -3 --version` 有回應。工作器只用標準函式庫 |
| [FFmpeg Windows 版本](https://ffmpeg.org/download.html#build-windows) | 解壓後將含 `ffmpeg.exe`、`ffprobe.exe` 的 `bin` 資料夾加入 Windows 使用者 PATH |
| NVIDIA Driver | 在新的 PowerShell 跑 `nvidia-smi`，確認可以看到 RTX 5070。監控無法讀取時會暫停 |
| [GitHub CLI](https://cli.github.com/)（選用） | `Pull.bat` 才需要。用 `gh auth login` 依提示完成瀏覽器登入，憑證由 CLI 與系統保管 |
| ComfyUI Desktop 與 Wan 模型 | 使用你已成功手動生成的環境。保留原有模型目錄和工作流節點，工具不下載模型，也不安裝自訂節點 |

安裝後關閉並重開 PowerShell，在**專案根目錄**依序確認：

```powershell
py -3 --version
ffmpeg -version
ffprobe -version
nvidia-smi
```

## 2. 匯出現有 YouTube_Wan22_T2V

1. 啟動 **ComfyUI Desktop**，開啟原有 `YouTube_Wan22_T2V`。在其設定或啟動資訊確認本機 HTTP 埠，預設範例是 **8188**。保持綁定 `127.0.0.1`。不需要防火牆入站規則、區網連接埠、路由器轉發或隧道。
2. 先在 Desktop 手動跑一次原圖，確認正負提示、長度／解析度、Sampler、輸出 FPS 及輸出檔都正常。若輸出節點只供預覽，請在副本上新增可以儲存一部 MP4 的節點。
3. 在工作流選單選 **Export (API)** 或 **Save (API Format)**。若看不到，先到 Settings 開啟 **Developer Mode**（名稱依 Desktop 版本而異）。存為 `local-comfyui\YouTube_Wan22_T2V.api.json`。API 格式的外層是節點 ID，每個節點有 `class_type` 和 `inputs`。普通編輯器 JSON 會出現 `nodes` 和 `links`，程式會拒絕。
4. 從專案根目錄執行：

```powershell
Copy-Item .\local-comfyui\config.example.json .\local-comfyui\config.json
py -3 -m shorts.local_video inspect .\local-comfyui\YouTube_Wan22_T2V.api.json
notepad .\local-comfyui\config.json
```

依 `inspect` 印出的節點對照設定檔。範例裡的標題是你可自行改名的範例。節點 ID 不固定，可以用唯一的 `"title"`，有同名節點時改用 `"id"`。例如 `{"id":"37","input":"text"}`，其中 37 要換成你看到的值。可用已成功手動跑過的輸出節點，保留模型、Sampler 及其他接線。

| 角色 | 常見欄位與判斷方式 |
| --- | --- |
| `positive`、`negative` | 指向各自的提示詞文字輸入（通常為 `text`） |
| `width`、`height`、`length` | 指向生成 latent 的寬、高、幀數輸入 |
| `fps` | 指向建立或合併視訊的 FPS（例如 `fps` 或 `frame_rate`） |
| `steps`、`seed` | 指向實際控制採樣的 literal 欄位（seed 也可能叫 `noise_seed`） |
| `filename_prefix`（選用） | 指向儲存節點檔名前綴，便於在 Desktop 查詢。沒有該欄時可從範例移除這個對照 |
| `camera_motion`、`duration_seconds`（選用） | 工作流若有專用文字或秒數欄才設定。否則鏡頭運動併入正提示，秒數用生成幀數和輸出時間控制 |
| `output_node` | 以標題或 ID 指向儲存**一部**視訊的節點 |

若 `inspect` 標示 `(linked)`，請把欄位對照到連線上游實際提供常數的節點。程式不會拆除接線，也不會猜兩個採樣器哪個生效。若自訂工作流有多段採樣或需要同時改多組 FPS 輸入，先在 Desktop 副本整理成共享常數再匯出。只匯入你信任的本機工作流和節點。

## 3. 設定 12 GB 顯存試跑

| `profile` | 生成解析度 | 輸出節點 FPS | 每段最多模型幀數 | 步數 |
| --- | --- | ---: | ---: | ---: |
| `low`（預設） | 384×672 | 16 | 49 | 12 |
| `balanced` | 448×800 | 20 | 65 | 20 |
| `quality` | 576×1024 | 24 | 81 | 28 |

可在 `overrides` 修改 `width`、`height`、`fps`、`max_frames`、`steps`。例如 `"overrides": {"steps": 16}`。寬高須為 32 的倍數，模型幀數為 `4n+1`。三檔是試跑起點，並未在實體 RTX 5070 驗證。FP16、Desktop 的卸載設定、節點與背景程式都會影響 12 GB VRAM／32 GB RAM 是否足夠，建議先用 `low` 驗證短片。

長鏡頭切成數段，逐段送出，保留原鏡頭的提示和時間軸。相同分鏡及基礎種子可重現每段種子。分段之間由模型獨立生成，成品連續性要人工看。FFmpeg 將畫面等比縮放補邊到 1080×1920、24 fps，按原分鏡長度裁切再合併。

## 4. 一鍵測試、取得分鏡及開始

1. 雙擊 `local-comfyui\Test.bat`。它使用模擬 ComfyUI 和合成測試素材做本機驗證，無需啟動 Desktop 或下載新模型。
2. 到 GitHub **Actions → YouTube Shorts trial → 已成功執行 → Artifacts**，下載含分鏡的 `shorts-review-*`，解壓，把選中的 `storyboard.json` 複製到 `local-comfyui\inbox\`。可使用已有的 `demo` 成品。早於分鏡功能的舊成品沒有這個檔案。先確認計畫，再排入佇列：

```powershell
py -3 -m shorts.local_video plan .\local-comfyui\inbox\storyboard.json
py -3 -m shorts.local_video enqueue .\local-comfyui\inbox\storyboard.json
.\local-comfyui\Start.bat
```

3. 若已登入 `gh`，可改用一鍵 `Pull.bat`，它從這個儲存庫 `main` 最近成功的 `shorts.yml` 取 `shorts-review-*` 中的分鏡。也可指定 Actions 網址 `/actions/runs/` 後的數字：

```powershell
.\local-comfyui\Pull.bat --run-id 123456789
.\local-comfyui\Start.bat
```

下載只接受大小受限的分鏡 JSON，GitHub 不提供本機可執行的 ComfyUI 工作流。若 CLI 成品下載被擋或過期，可用登入後的瀏覽器下載、解壓，再使用 `enqueue`。不要把登入權杖貼到設定檔、聊天室或 GitHub。

## 5. 暫停、續跑與故障處理

- **停止**：雙擊 `Stop.bat`。工作器偵測本機停止旗標後會停止送新任務並保存目前 prompt ID。已在 Desktop 生成的任務可能繼續；需立即停止時，在 Desktop 確認任務後按 **Interrupt**。FFmpeg 本機處理中的步驟會在階段邊界檢查停止旗標。
- **續跑**：先確認溫度和 Desktop 狀態，再執行以下指令。相同分鏡與種子會找到原任務；已完成且雜湊一致的分段會略過。若送件回應遺失，工作器先查原 prompt ID 或佇列／歷史中的關聯值，查不到會停下等待核對。

```powershell
py -3 -m shorts.local_video status
py -3 -m shorts.local_video resume
.\local-comfyui\Start.bat
```

- **溫度保護**：`pause_c`（80°C）阻擋新段直到降溫。 `stop_c`（88°C）或遙測失效會保存停止旗標，嘗試移除屬於本工作器的待跑任務。運行中任務預設由你在 Desktop 停止。只有在確定 Desktop 為專用實例、且無其他工作會同時送件時，才將 `interrupt_dedicated_instance` 設為 `true`，工作器會在確認唯一運行中的任務是自己的 prompt 後要求中斷。不要依賴此機制取代硬體本身的散熱保護。
- **逾時／未開啟**：先核對 Desktop 和埠。若已有 prompt ID，工作器會保留它，讓後續從歷史取回完成的結果。等待上限可用 `timeout_seconds` 調整，預設每段 1,200 秒。未確認接受的送件不會自動重送。
- **顯存不足或品管拒收**：查看 `status` 及 Desktop。先確認原任務已停止，降低 profile 或幀數後，用新種子重新排入，保留原資料供對照。例如 `py -3 -m shorts.local_video enqueue .\local-comfyui\inbox\storyboard.json --seed 1`。
- **同一佇列只開一個工作器**。不要在執行中換 `output_dir` 或工作流程。設定變動時，原任務須用原設定續跑，或用新的種子建立新任務。

## 6. 驗收與輸出管理

在 `local-comfyui\local-output\<job-id>\` 查看：

- `short.mp4`：通過品管的 1080×1920、24 fps 影片。逐鏡轉碼及合併後均檢查完整解碼、解碼幀數、黑畫面、長度、解析度及檔案雜湊。
- `captions.srt`、`audio-plan.json`：字幕與配音時間、音效及背景音樂的預留欄位。此版輸出純畫面，音訊尚未混合。
- `quality.json`：自動品管結果。請另播放確認**動作自然度、鏡頭連續性、故事品質**。
- `job.json`、`resources.jsonl`：佇列狀態、GPU 溫度／用量、顯存與各段耗時。若 ComfyUI 回傳開始及完成事件，另記實際生成秒數；提交到完成的耗時含排隊。只整理已完成且已備份的資料夾；保留要續跑的任務及其分段。

本工具沒有 YouTube 上傳功能。若雲端已製作或私人上傳同一題材，本機只產生供驗收的畫面檔。

### 正式帳本下載 403

已確認正式排程的 `shorts-state-*-final` 存在且尚未到期，但雲端開發環境在取 ZIP 時再次遇到 HTTP 403。這次未取得或核對內部的 `trial.json`。若需檢視原帳本，點開成功排程的 **Artifacts**，用已登入的 GitHub 瀏覽器下載該次的 final 成品。若同樣被拒絕，先核對 GitHub 帳號的儲存庫讀取權限。保留正式成品，避免用本機工作器或模擬測試資料取代帳本。
