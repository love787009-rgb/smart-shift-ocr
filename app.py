import io
import os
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
<p>免費開源 OCR 測試服務。選擇或拍攝名單照片，辨識結果會顯示在下方供你核對。</p>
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
go.onclick=async()=>{const f=photo.files[0];if(!f)return;go.disabled=true;status.textContent='正在辨識，免費主機若剛休眠可能需要等待…';result.value='';
try{const fd=new FormData();fd.append('image',f);const r=await fetch('/api/ocr',{method:'POST',body:fd});const j=await r.json();if(!r.ok)throw new Error(j.error||'辨識失敗');result.value=j.text||'';status.textContent=j.text?'辨識完成，請核對文字。':'引擎已執行，但沒有讀到文字。請拍清楚、正面、近距離照片再試。';}
catch(e){status.textContent='錯誤：'+e.message;}finally{go.disabled=false;}};
document.querySelector('#copy').onclick=async()=>{await navigator.clipboard.writeText(result.value);status.textContent='已複製辨識結果。';};
</script>
</html>
"""

@app.get("/")
def home():
    return render_template_string(PAGE)

def variants(image):
    im = ImageOps.exif_transpose(image).convert("RGB")
    # Upscale small phone screenshots; cap dimensions to control free-instance memory.
    scale = min(3.0, max(1.5, 2200 / max(im.size)))
    im = im.resize((int(im.width * scale), int(im.height * scale)), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(im)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    sharp = gray.filter(ImageFilter.UnsharpMask(radius=2, percent=160, threshold=3))
    contrast = ImageEnhance.Contrast(sharp).enhance(1.5)
    return [contrast, ImageOps.autocontrast(gray, cutoff=2)]

@app.post("/api/ocr")
def ocr():
    if "image" not in request.files:
        return jsonify(error="沒有收到照片檔案"), 400
    f = request.files["image"]
    try:
        image = Image.open(io.BytesIO(f.read()))
        best = ""
        # Multiple segmentation modes help with tabular names and scattered cells.
        for img in variants(image):
            for psm in (6, 11, 12):
                config = f"--oem 1 --psm {psm}"
                text = pytesseract.image_to_string(img, lang="chi_tra+eng", config=config)
                if len(text.strip()) > len(best.strip()):
                    best = text
                if len(best.strip()) > 20:
                    break
            if len(best.strip()) > 20:
                break
        return jsonify(text=best.strip())
    except Exception as exc:
        return jsonify(error=f"照片處理失敗：{str(exc)[:240]}"), 500

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
