# Smart Shift 免費中文 OCR 測試服務

## 功能
- 使用 Tesseract 開源 OCR，支援繁體中文與英文。
- 不需要付費 OCR API 或 API 金鑰。
- 上傳照片後回傳辨識文字，可人工修改。
- 不將上傳照片寫入伺服器磁碟。

## 免費主機限制
Render Free Web Service 閒置 15 分鐘會休眠；下次喚醒約需一分鐘。免費方案適合測試，不建議直接承載正式員工個資或正式營運。

## 部署方式（需要 GitHub 帳號）
1. 將本資料夾內容建立成一個 GitHub repository。
2. 登入 Render，選 New > Blueprint。
3. 連接該 GitHub repository，Render 會讀取 render.yaml。
4. 確認服務方案為 Free，再建立服務。
5. 部署完成後開啟 Render 提供的 `onrender.com` 網址。
6. 用手機選取或拍攝名單照片，按「開始辨識姓名」。

## 注意
- OCR 對彩色表格、格線、低解析度字體可能仍會漏字或誤字，必須人工核對。
- 本服務目前是獨立測試頁，尚未連接原本 Netlify 上的 Smart Shift。
- 免費服務會休眠，且可能重啟；不要把它當成正式雲端資料庫。
