import io
import os
import re
import unicodedata
from flask import Flask, request, jsonify, render_template_string
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import pytesseract

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

PAGE = r"""
<!doctype html>
<html lang="zh-Hant"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Shift 中文名單辨識測試</title>
<style>
body{font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#f2f6f3;color:#18352d;margin:0;padding:18px;max-width:720px;margin:auto}
.card{background:white;border:1px solid #dce7e1;border-radius:16px;padding:16px;margin:12px 0}
h1{font-size:22px}button{background:#176b56;color:white;border:0;border-radius:10px;padding:13px;width:100%;font-size:16px;margin-top:12px}
input,textarea{width:100%;box-sizing:border-box;padding:12px;border:1px solid #cbd9d1;border-radius:10px;font:inherit}
textarea{min-height:220px;margin-top:8px}img{max-width:100%;margin-top:10px;border-radius:10px}
small{color:#64766d}.status{white-space:pre-wrap;color:#34594a}
</style>
<div class="card"><h1>Smart Shift｜中文名單辨識測試</h1>
<p>選擇或拍攝名單照片。系統會嘗試多種繁體中文辨識方式，並挑選中文字較完整的結果。</p>
<input id="photo" type="file" accept="image/*" capture="environment">
<img id="preview" hidden>
<button id="go" disabled>開始辨識姓名</button>
<p id="status" class="status">等待選擇照片。</p></div>
<div class="card"><b>辨識結果（可手動修改）</b>
<textarea id="result" placeholder="辨識完成後顯示文字…"></textarea>
<button id="copy" type="button">複製辨識結果</button>
<small>請人工確認姓名及括號註記。照片只在本次請求處理，不會寫入伺服器磁碟。</small></div>
<script>
const photo=document.querySelector('#photo'),go=document.querySelector('#go'),preview=document.querySelector('#preview'),status=document.querySelector('#status'),result=document.querySelector('#result');
photo.onchange=()=>{const f=photo.files[0];if(!f)return;preview.src=URL.createObjectURL(f);preview.hidden=false;go.disabled=false;status.textContent='照片已載入。';};
go.onclick=async()=>{const f=photo.files[0];if(!f)return;go.disabled=true;status.textContent='正在辨識繁體中文，可能需要一點時間…';result.value='';
try{const fd=new FormData();fd.append('image',f);const r=await fetch('/api/ocr',{method:'POST',body:fd});const j=await r.json();if(!r.ok)throw new Error(j.error||'辨識失敗');result.value=j.text||'';status.textContent=j.text?'辨識完成。系統已比較多種結果，請核對姓名、括號和地點註記。':'引擎已執行，但沒有讀到可用文字。請拍清楚、正面、近距離照片再試。';}
catch(e){status.textContent='錯誤：'+e.message;}finally{go.disabled=false;}};
document.querySelector('#copy').onclick=async()=>{await navigator.clipboard.writeText(result.value);status.textContent='已複製辨識結果。';};
</script>
</html>
"""

def make_variants(image):
    im = ImageOps.exif_transpose(image).convert("RGB")
    # Upscale to improve the small characters in spreadsheet cells.
    scale = min(4.0, max(2.0, 2600 / max(im.size)))
    im = im.resize((max(1, int(im.width * scale)), max(1, int(im.height * scale))), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(im)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    sharp = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=180, threshold=2))
    contrast = ImageEnhance.Contrast(sharp).enhance(1.8)
    # Adaptive-ish global threshold as a separate candidate; retain grayscale too.
    threshold = contrast.point(lambda p: 255 if p > 168 else 0)
    return [contrast, sharp, threshold]

def quality_score(text):
    text = text.strip()
    if not text:
        return -1000
    cjk = sum(1 for ch in text if '\u3400' <= ch <= '\u9fff')
    latin = sum(1 for ch in text if ('a' <= ch.lower() <= 'z'))
    digits = sum(1 for ch in text if ch.isdigit())
    # Prefer Chinese characters strongly; avoid selecting English-looking garbage.
    return cjk * 5 + digits * 0.5 - latin * 1.4 - len(re.findall(r'[^\\w\\s\\u3400-\\u9fff，。；：（）()\\-]', text)) * 0.2

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.post("/api/ocr")
def ocr():
    if "image" not in request.files:
        return jsonify(error="沒有收到照片檔案"), 400
    try:
        image = Image.open(io.BytesIO(request.files["image"].read()))
        candidates = []
        variants = make_variants(image)
        # Run every combination; do not stop at the first non-empty English-like result.
        for idx, img in enumerate(variants):
            for psm in (6, 11, 12, 4):
                config = f"--oem 1 --psm {psm}"
                text = pytesseract.image_to_string(img, lang="chi_tra", config=config)
                candidates.append((quality_score(text), text, idx, psm))
        candidates.sort(key=lambda x: x[0], reverse=True)
        best = candidates[0][1].strip() if candidates else ""
        return jsonify(text=best)
    except Exception as exc:
        return jsonify(error=f"照片處理失敗：{str(exc)[:240]}"), 500

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
