# 物流路徑優化系統

Flask + SQLite 後端，Leaflet.js 前端，三種路徑演算法（貪婪、貪婪 + 2-opt、暴力窮舉）。

## 專案結構

```
app.py            後端（API + 演算法 + 資料庫）
requirements.txt  套件清單
static/index.html 前端（地圖、介面）
```

## 本機執行

```
pip install -r requirements.txt
python app.py
```

瀏覽器開 http://localhost:5000

## 部署到 Render（免費）

1. 把整個資料夾推到 GitHub（新建一個 repository）
2. 登入 https://render.com → New → Web Service → 連結該 repository
3. 設定：
   - Runtime: Python 3
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
   - Instance Type: Free
4. 部署完成後會得到一個 `https://xxxx.onrender.com` 網址

## 注意

- Render 免費方案閒置約 15 分鐘會休眠，第一次開啟要等約 1 分鐘。Demo 前先開一次網址暖機。
- 免費方案的磁碟不保證持久，重新部署或重啟後 SQLite 內的執行紀錄可能被清空，訂單會自動重建。
- 後端沒開時，前端會自動退回「本地模式」，演算法改在瀏覽器內執行。
- 暴力窮舉限制 9 個點；單次請求最多 50 個點。

## API

| 方法 | 路徑 | 說明 |
|---|---|---|
| GET | /api/health | 健康檢查 |
| GET | /api/orders | 取得訂單 |
| POST | /api/optimize | 執行單一演算法 `{orders, algorithm}` |
| POST | /api/compare | 同時執行三種演算法 `{orders}` |
| GET | /api/runs?limit=20 | 最近的執行紀錄 |
