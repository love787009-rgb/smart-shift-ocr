import io
import os
from flask import Flask, request, jsonify, render_template_string
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import pytesseract

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 12 * 1024 * 1024

PAGE = r"""
<!doctype html>
<html lang="zh-Hant">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smart Shift｜直向欄位 OCR</title>
<style>
*{box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,"Noto Sans TC",sans-serif;background:#f2f6f3;color:#18352d;margin:0;padding:14px;max-width:760px;margin:auto}
.card{background:white;border:1px solid #dce7e1;border-radius:16px;padding:16px;margin:12px 0}
h1{font-size:22px;margin:0 0 8px}
p{line-height:1.55}
button{background:#176b56;color:white;border:0;border-radius:10px;padding:13px;width:100%;font-size:16px;margin-top:12px}
button:disabled{opacity:.5}
input,textarea{width:100%;padding:12px;border:1px solid #cbd9d1;border-radius:10px;font:inherit}
textarea{min-height:220px;margin-top:8px}
#stage{width:100%;overflow:hidden;margin-top:10px;border:1px solid #ccd8d1;border-radius:10px;touch-action:none}
canvas{display:block;width:100%;height:auto;touch-action:none}
small,.hint{color:#64766d}
.status{white-space:pre-wrap;color:#34594a}
#clear{background:#e8efeb;color:#214b3d}
</style>
<div class="card">
<h1>Smart Shift｜直向欄位辨識</h1>
<p>先上傳排班表照片，再用手指或滑鼠框選<strong>一個直向欄位</strong>。請從欄位左上角拖曳到右下角，盡量包含整欄姓名，不要框到隔壁欄。</p>
<input id="photo" type="file" accept="image/*" capture="environment">
<div id="stage" hidden><canvas id="canvas"></canvas></div>
<button id="clear" type="button" hidden>清除框選，重新選取</button>
<p id="status" class="status">等待選擇照片。</p>
<button id="go" disabled>辨識這一整欄</button>
</div>
<div class="card">
<b>辨識結果（可手動修改）</b>
<textarea id="result" placeholder="辨識完成後，每行顯示一筆辨識文字…"></textarea>
<button id="copy" type="button">複製辨識結果</button>
<small>辨識後請核對姓名及括號註記。照片只在本次請求處理，不會寫入伺服器磁碟。</small>
</div>
<script>
const photo=document.querySelector('#photo'),canvas=document.querySelector('#canvas'),ctx=canvas.getContext('2d');
const stage=document.querySelector('#stage'),go=document.querySelector('#go'),status=document.querySelector('#status');
const result=document.querySelector('#result'),clearBtn=document.querySelector('#clear');
let original=null,dragging=false,start=null,selection=null,displayScale=1;
function draw(){
 if(!original)return;
 ctx.clearRect(0,0,canvas.width,canvas.height);ctx.drawImage(original,0,0,canvas.width,canvas.height);
 if(selection){
  const x=selection.x*canvas.width,y=selection.y*canvas.height,w=selection.w*canvas.width,h=selection.h*canvas.height;
  ctx.fillStyle='rgba(20,150,100,.16)';ctx.fillRect(x,y,w,h);
  ctx.strokeStyle='#00a66a';ctx.lineWidth=Math.max(3,canvas.width/450);ctx.strokeRect(x,y,w,h);
 }
}
photo.onchange=()=>{
 const f=photo.files[0];if(!f)return;
 const url=URL.createObjectURL(f);const im=new Image();
 im.onload=()=>{
  original=im;const maxW=1100;displayScale=Math.min(1,maxW/im.naturalWidth);
  canvas.width=Math.round(im.naturalWidth*displayScale);canvas.height=Math.round(im.naturalHeight*displayScale);
  stage.hidden=false;clearBtn.hidden=false;selection=null;draw();
  go.disabled=true;status.textContent='照片已載入。請在圖片上框選一個直向欄位。';
  URL.revokeObjectURL(url);
 };im.src=url;
};
function point(e){
 const r=canvas.getBoundingClientRect();
 return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};
}
canvas.addEventListener('pointerdown',e=>{
 if(!original)return;canvas.setPointerCapture(e.pointerId);start=point(e);selection={x:start.x,y:start.y,w:0,h:0};dragging=true;draw();
});
canvas.addEventListener('pointermove',e=>{
 if(!dragging)return;const p=point(e);
 selection={x:Math.min(start.x,p.x),y:Math.min(start.y,p.y),w:Math.abs(p.x-start.x),h:Math.abs(p.y-start.y)};
 draw();
});
function finish(e){
 if(!dragging)return;dragging=false;const p=point(e);
 selection={x:Math.min(start.x,p.x),y:Math.min(start.y,p.y),w:Math.abs(p.x-start.x),h:Math.abs(p.y-start.y)};
 if(selection.w<.025||selection.h<.05){selection=null;go.disabled=true;status.textContent='框選範圍太小，請重新框選整個欄位。';}
 else{go.disabled=false;status.textContent='已框選直向欄位。確認綠色框線完整包住要辨識的姓名，再按下辨識。';}
 draw();
}
canvas.addEventListener('pointerup',finish);canvas.addEventListener('pointercancel',finish);
clearBtn.onclick=()=>{selection=null;go.disabled=true;draw();status.textContent='已清除框選，請重新框選一整欄。';};
go.onclick=async()=>{
 const f=photo.files[0];if(!f||!selection)return;
 go.disabled=true;status.textContent='正在辨識所選欄位，請稍候…';result.value='';
 try{
  const fd=new FormData();fd.append('image',f);fd.append('x',selection.x);fd.append('y',selection.y);fd.append('w',selection.w);fd.append('h',selection.h);
  const r=await fetch('/api/ocr',{method:'POST',body:fd});const j=await r.json();
  if(!r.ok)throw new Error(j.error||'辨識失敗');
  result.value=j.text||'';
  status.textContent=j.text?'辨識完成。結果已依直向欄位讀取，請人工核對姓名。':'沒有讀到可用文字，請放大照片或重新框選欄位。';
 }catch(e){status.textContent='錯誤：'+e.message;}finally{go.disabled=!selection;}
};
document.querySelector('#copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(result.value);status.textContent='已複製辨識結果。';}
 catch(e){result.select();document.execCommand('copy');status.textContent='已複製辨識結果。';}
};
</script>
</html>
"""

def prepare_crop(image, box):
    """Crop the selected column and prepare one OCR-friendly image."""
    im = ImageOps.exif_transpose(image).convert("L")
    x, y, w, h = box
    left = max(0, min(im.width - 1, int(x * im.width)))
    top = max(0, min(im.height - 1, int(y * im.height)))
    right = max(left + 1, min(im.width, int((x + w) * im.width)))
    bottom = max(top + 1, min(im.height, int((y + h) * im.height)))
    im = im.crop((left, top, right, bottom))

    # A moderate upscale is usually enough for printed spreadsheet cells.
    scale = min(3.0, max(1.5, 2000 / max(im.size)))
    im = im.resize(
        (max(1, int(im.width * scale)), max(1, int(im.height * scale))),
        Image.Resampling.BILINEAR
    )
    im = ImageOps.autocontrast(im)
    im = ImageEnhance.Contrast(im).enhance(1.35)
    return im

def quality_score(text):
    text = text.strip()
    if not text:
        return -1000
    cjk = sum(1 for ch in text if "\u3400" <= ch <= "\u9fff")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    digits = sum(1 for ch in text if ch.isdigit())
    return cjk * 5 + digits * 0.5 - latin * 1.4

@app.get("/")
def home():
    return render_template_string(PAGE)

@app.post("/api/ocr")
def ocr():
    if "image" not in request.files:
        return jsonify(error="沒有收到照片檔案"), 400
    try:
        image = Image.open(io.BytesIO(request.files["image"].read()))
        try:
            box = tuple(float(request.form[k]) for k in ("x", "y", "w", "h"))
        except (KeyError, ValueError):
            return jsonify(error="請先在照片上框選一個直向欄位"), 400
        x, y, w, h = box
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1 and x + w <= 1.001 and y + h <= 1.001):
            return jsonify(error="框選範圍不正確，請重新選取"), 400

        img = prepare_crop(image, box)

        # 表格欄位通常有水平格線；先找格線，再逐格 OCR，避免整欄只讀到一格。
        gray = ImageOps.autocontrast(img.convert("L"))
        bw = gray.point(lambda px: 0 if px < 155 else 255, mode="1")
        pixels = bw.load()
        width, height = bw.size

        line_rows = []
        min_dark = max(8, int(width * 0.52))
        for yy in range(height):
            dark = sum(1 for xx in range(width) if pixels[xx, yy] == 0)
            if dark >= min_dark:
                line_rows.append(yy)

        groups = []
        for yy in line_rows:
            if not groups or yy > groups[-1][-1] + 1:
                groups.append([yy])
            else:
                groups[-1].append(yy)
        boundaries = [int(sum(group) / len(group)) for group in groups]

        cell_texts = []
        if len(boundaries) >= 2:
            left = max(0, int(width * 0.055))
            right = min(width, int(width * 0.945))
            for top_line, bottom_line in zip(boundaries, boundaries[1:]):
                top, bottom = top_line + 2, bottom_line - 2
                if bottom - top < 7:
                    continue
                cell = gray.crop((left, top, right, bottom))
                hist = cell.histogram()
                dark_pixels = sum(hist[:190])
                if dark_pixels < max(10, int(cell.width * cell.height * 0.008)):
                    continue
                scale = min(4.0, max(2.5, 100 / max(1, cell.height)))
                cell = cell.resize(
                    (max(1, int(cell.width * scale)), max(1, int(cell.height * scale))),
                    Image.Resampling.LANCZOS
                )
                cell = ImageOps.autocontrast(cell)
                line = pytesseract.image_to_string(
                    cell, lang="chi_tra",
                    config="--oem 1 --psm 7 -c preserve_interword_spaces=1",
                    timeout=8
                ).strip()
                if line:
                    cell_texts.append(line)

        if len(cell_texts) >= 2:
            best = "\\n".join(cell_texts)
        else:
            # 格線不明顯時，退回整欄辨識。
            best = pytesseract.image_to_string(
                img, lang="chi_tra", config="--oem 1 --psm 6", timeout=25
            ).strip()
            if not best:
                best = pytesseract.image_to_string(
                    img, lang="chi_tra", config="--oem 1 --psm 11", timeout=15
                ).strip()
        return jsonify(text=best)
    except Exception as exc:
        return jsonify(error=f"照片處理失敗：{str(exc)[:240]}"), 500

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
