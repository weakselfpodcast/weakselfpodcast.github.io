# weak self Podcast RSS

首頁、頁尾、網頁自動探索和 Podcast RSS 的 `atom:link rel="self"` 共用 `_config.yml` 的 `podcast_feed_url`。播放器訂閱 `/podcast.xml`，`/feed.xml` 仍提供官網文章摘要。

## 本機產生與檢查

在 repo 根目錄使用 Python 3.11。第一次先安裝依賴套件。

```sh
python3.11 -m venv _podcast/.venv
. _podcast/.venv/bin/activate
python -m pip install -r _podcast/requirements.txt
```

進入虛擬環境後執行以下指令。產生和檢查都不需連線。

```sh
python -B _podcast/generate.py
python -B _podcast/generate.py --check
python -B -m unittest discover -s _podcast -v
```

如已有 Jekyll 建置結果，設定 `PAGES_OUTPUT=_site` 可一起驗證網站。

```sh
PAGES_OUTPUT=_site python -B -m unittest discover -s _podcast -v
```

GitHub Actions 會比對產物、建置 Jekyll、跑全部測試。它只有讀取 repo 的權限，不會更新檔案或部署。原有 GitHub Pages 發布流程獨立運作。

## 新增單集

1. 建立 `_posts/YYYY-MM-DD-集數.md`，更新 `index.md` 的單集連結。RSS 的單集標題和 show note 直接讀取文章。產生器會移除播放器和 Substack 嵌入碼，將 Markdown 轉為 HTML，補齊相對網址。
2. 在 `_podcast/catalog.json` 的 `items` 最前面加一筆，沿用最新集的欄位。填入作者、季數、集數、內容分級、封面、R2 音檔直連網址、實際位元組數和秒數。`pubDate` 使用含時區的 RFC 2822 日期，依時間由新到舊排列。
3. 已在別處發行的單集要沿用原始 GUID、發行時間和集數。首次自行發行的新集才產生一次 UUID，之後即使改標題或換音檔也要保留。音檔網址必須唯一、公開且不會過期。
4. 重新產生並檢查 `podcast.xml`。一起檢視文章、首頁、目錄和 XML 的差異。所有檔案都會在公開 repo 中可見。請勿放入私用 feed、簽名網址、憑證或未公開的逐字稿。

## 媒體路徑

R2 的 MP3 固定用 `N/N.mp3`，集數不補零，例如 `0/0.mp3`、`1/1.mp3`、`115/115.mp3`。獨立試聽集用 `trailer/trailer.mp3`。

- 在目錄填入 `https://audio.weakself.dev/115/115.mp3` 這類直連網址。產生器會依 [OP3 格式](https://op3.dev/setup) 自動產生 `https://op3.dev/e/audio.weakself.dev/115/115.mp3`，只加一次前綴。換音檔時同步核對 `length` 等於新檔的位元組數。
- 共用節目封面為 `https://audio.weakself.dev/cover.jpg`。特別版放在該集目錄，例如 `87/cover.jpg`。已公開的 WebVTT 放在 `N/N.vtt`。這兩類媒體直接使用 CDN 網址。
- CI 離線核對媒體路徑、歷史音檔總大小和第 115 集成品大小。刻意更換歷史檔案時，先核對線上實檔和新大小，再更新對應斷言。CI 不會對 OP3 發出下載請求。

以下指令會在終端機列出 JSON 清單，含 GUID、目錄中的音檔網址、位元組數和 R2 路徑。它不會下載音檔、上傳或改寫 RSS。

```sh
python -B _podcast/generate.py --r2-plan
```

## 核對遷移

節目簡介取自官網 `_config.yml`。試聽集沒有單獨的文章，`_podcast/trailer.md` 保留 2019-08-25 官網首頁的三人版介紹（`7701623`）。匯入器不讀取 Substack 的單集標題、內文或文章連結。

2026-12-23 的 Substack 公開 RSS 含第 0 到 115 集和獨立試聽集，共 117 筆。原本 111 個 UUID 和 6 個 `substack:post:…` 都要保留，`isPermaLink` 均為 `false`。原 RSS 沒有節目層級的 `podcast:guid`。程式以固定摘要核對這批單集的 GUID、發布時間、集數、季數與類型，允許日後更換媒體來源。

若要核對舊版，使用 repo 外的原始公開 RSS 備份。以下指令只會建立新檔，拒絕覆寫。舊備份只用於核對歷史資料，重新匯出的舊目錄還需要更新媒體路徑、大小和節目作者才能用於新 feed。日常更新不需重新匯入。

```sh
python -B _podcast/generate.py --import-rss /path/to/original.rss --catalog /path/to/new-catalog.json
```

官網正文中的電子報與文章連結原樣保留。官網發布後，先在播放器手動加入 `https://weakself.dev/podcast.xml`，核對歷史集數、播放和快轉。切換音檔來源時要核對實際公開檔案的大小與長度，並檢查直接網址和 OP3 轉址後的 HEAD 及 Range 回應。確認新網址都能獨立使用後，再設定 Substack 轉址。不要把舊 RSS 的 `itunes:new-feed-url` 複製回新 RSS。
