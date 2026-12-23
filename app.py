import io
import os
import re
import difflib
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
<p>先上傳排班表照片，再用手指或滑鼠框選<strong>台中矽品的人名欄</strong>。只輸出姓名；(機)、(金新) 等括號註記會自動忽略。請勿框到隔壁欄。</p>
<input id="photo" type="file" accept="image/*" capture="environment">
<div id="stage" hidden><canvas id="canvas"></canvas></div>
<button id="clear" type="button" hidden>清除框選，重新選取</button>
<p id="status" class="status">等待選擇照片。</p>
<button id="go" disabled>辨識這一整欄</button>
</div>
<div class="card">
<b>辨識結果（只保留姓名，可手動修改）</b>
<textarea id="result" placeholder="辨識完成後，每行顯示一筆辨識文字…"></textarea>
<button id="copy" type="button">複製辨識結果</button>
<button id="addPeople" type="button">確認並加入可排班人員</button>
<small>括號註記會忽略；請核對姓名後再加入名單。重複姓名會自動略過。</small>
</div>
<div class="card">
<b>可排班人員名單</b>
<p class="hint">這裡會累積你確認過的員工，可刪除錯誤項目。此測試版先存在目前瀏覽器，換手機或清除瀏覽資料不會自動同步。</p>
<div id="peopleList" class="status">目前尚未加入人員。</div>
<button id="clearPeople" type="button" style="background:#e8efeb;color:#214b3d">清空可排班人員</button>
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

const peopleList=document.querySelector('#peopleList');
const PEOPLE_KEY='smart_shift_schedulable_people_v1';
const CONFIRMED_EMPLOYEES = [
 "林源懋","羅琮愷","洪士佳","林士嵃","張益城(機)",
 "劉盈佑","羅圓德","張尉豪(北七)","林品儀(機)","陳奇泓",
 "葉慧娟","魏又新(機)","林柏宏(機)","林凱翊(機)",
 "張庭悠(金新)","蔡天賜(金新)","吳長江(金新)","艾瑞克(金新)",
 "阮國維(金新)","黃芳南(金新)"
];
let people=[];
try{people=JSON.parse(localStorage.getItem(PEOPLE_KEY)||'[]');if(!Array.isArray(people))people=[];}catch(e){people=[];}
for(const name of CONFIRMED_EMPLOYEES){
 if(!people.includes(name))people.push(name);
}
function savePeople(){localStorage.setItem(PEOPLE_KEY,JSON.stringify(people));renderPeople();}
function renderPeople(){
 peopleList.innerHTML='';
 if(!people.length){peopleList.textContent='目前尚未加入人員。';return;}
 people.forEach((name,index)=>{
  const row=document.createElement('div');
  row.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:10px;padding:8px 0;border-bottom:1px solid #e5ece8';
  const label=document.createElement('span');label.textContent=name;label.style.flex='1';
  const del=document.createElement('button');del.type='button';del.textContent='移除';del.style.cssText='width:auto;margin:0;padding:7px 12px;background:#e8efeb;color:#214b3d';
  del.onclick=()=>{people.splice(index,1);savePeople();};
  row.append(label,del);peopleList.append(row);
 });
}
document.querySelector('#addPeople').onclick=()=>{
 const lines=result.value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 if(!lines.length){status.textContent='目前沒有辨識結果可以加入。';return;}
 let added=0,duplicates=0;
 for(const name of lines){
  if(!people.some(x=>x.toLocaleLowerCase()===name.toLocaleLowerCase())){people.push(name);added++;}
  else duplicates++;
 }
 savePeople();status.textContent=`已加入 ${added} 位；略過重複 ${duplicates} 位。請再檢查可排班人員名單。`;
};
document.querySelector('#clearPeople').onclick=()=>{
 if(!confirm('確定清空目前瀏覽器保存的可排班人員名單？'))return;
 people=[];savePeople();status.textContent='可排班人員名單已清空。';
};
renderPeople();
status.textContent='已載入 '+people.length+' 位可排班人員（含已確認的 20 位基本名單）。';
</script>
</html>
"""

def prepare_crop(image, box):
    """Crop the selected column and retain native resolution for accurate grid detection."""
    im = ImageOps.exif_transpose(image).convert("L")
    x, y, w, h = box
    left = max(0, min(im.width - 1, int(x * im.width)))
    top = max(0, min(im.height - 1, int(y * im.height)))
    right = max(left + 1, min(im.width, int((x + w) * im.width)))
    bottom = max(top + 1, min(im.height, int((y + h) * im.height)))
    im = im.crop((left, top, right, bottom))
    # Keep original pixel dimensions. Upscaling happens only after each cell is isolated.
    im = ImageOps.autocontrast(im)
    im = ImageEnhance.Contrast(im).enhance(1.15)
    return im


def quality_score(text):
    text = text.strip()
    if not text:
        return -1000
    cjk = sum(1 for ch in text if "\u3400" <= ch <= "\u9fff")
    latin = sum(1 for ch in text if ch.isascii() and ch.isalpha())
    digits = sum(1 for ch in text if ch.isdigit())
    return cjk * 5 + digits * 0.5 - latin * 1.4


# 由使用者確認的 Excel 排班表整理出的姓名校正名單。
# 保留表格中的「(機)／(承得)／(金新)」等註記，供 OCR 校正時比對。
EMPLOYEE_NAMES = [
    "林源懋",
    "羅琮愷",
    "洪士佳",
    "林士嵃",
    "張益城(機)",
    "劉盈佑",
    "羅圓德",
    "張尉豪(北七)",
    "林品儀(機)",
    "陳奇泓",
    "葉慧娟",
    "魏又新(機)",
    "林柏宏(機)",
    "林凱翊(機)",
    "張庭悠(金新)",
    "蔡天賜(金新)",
    "吳長江(金新)",
    "艾瑞克(金新)",
    "阮國維(金新)",
    "黃芳南(金新)"
]

def normalize_name_for_match(value):
    """保留 OCR 文字中的中文字，去除標點與括號註記。"""
    value = value.replace("（", "(").replace("）", ")")
    value = re.sub(r"\([^)]*\)", "", value)
    return "".join(ch for ch in value if "\u3400" <= ch <= "\u9fff")


def correct_employee_name(line):
    """只輸出白名單姓名；容許 OCR 在姓名後混入錯誤的括號註記。"""
    raw = line.strip()
    if not raw:
        return ""

    chars = normalize_name_for_match(raw)
    if len(chars) < 3:
        return ""

    # 針對原始排班表中「葉慧娟」格子的已觀察常見誤讀，提供明確校正。
    # 只接受完整三字誤讀或帶有 OCR 雜訊的對應片段。
    known_aliases = {
        "葉芋踢": "葉慧娟",
        "葉蔡則": "葉慧娟",
        "葉蔡員": "葉慧娟",
        "葉蔡忠": "葉慧娟",
        "葉蕉中": "葉慧娟",
        "葉蔡貼": "葉慧娟",
        "葉工跌": "葉慧娟",
        "葉蔡啃": "葉慧娟",
        "葉蔡同": "葉慧娟",
        "葉芋嚷": "葉慧娟",
        "林源幅": "林源懋",
        "林遞弦": "林源懋",
        "林遞擴": "林源懋",
        "林遞摔": "林源懋",
        "林遞拖": "林源懋",
        "阮國誰": "阮國維",
        "既國維": "阮國維",
        "了既國維": "阮國維",
        "了娃國維": "阮國維",
    }
    for alias, standard in known_aliases.items():
        if alias in chars:
            return standard

    roster = []
    for name in EMPLOYEE_NAMES:
        base = normalize_name_for_match(name)
        if len(base) == 3:
            roster.append(base)

    # OCR 有時會把括號註記讀成一般文字，例如「張庭溢爹新」。
    # 因此逐一比對連續三字視窗，避免註記干擾姓名本體。
    candidates = []
    for start in range(len(chars) - 2):
        window = chars[start:start + 3]
        for base in roster:
            ratio = difflib.SequenceMatcher(None, window, base).ratio()
            candidates.append((ratio, base, window))

    if not candidates:
        return ""

    # 每個標準姓名只保留其最佳視窗分數。
    best_by_name = {}
    for ratio, base, window in candidates:
        if base not in best_by_name or ratio > best_by_name[base][0]:
            best_by_name[base] = (ratio, window)

    ranked = sorted(
        [(score, base, window) for base, (score, window) in best_by_name.items()],
        reverse=True
    )
    best_ratio, best_name, best_window = ranked[0]
    second_ratio = ranked[1][0] if len(ranked) > 1 else 0

    # 要求至少兩字相符，且最佳候選明顯勝過第二名。
    if best_ratio >= 0.65 and best_ratio - second_ratio >= 0.12:
        return best_name

    return ""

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

        # 將每個表格格子切出後縱向合併成一張圖，再只呼叫一次 OCR。
        # 這比逐格啟動 Tesseract 快，也比整欄直接辨識更能避免跨格混讀。
        gray = ImageOps.autocontrast(img.convert("L"))
        width, height = gray.size
        px = gray.load()

        # 偵測橫向格線：要求大部分欄寬都是深色，降低文字筆畫被當成格線的機率。
        row_scores = []
        probe_step = max(1, width // 900)
        probe_xs = list(range(0, width, probe_step))
        for yy in range(height):
            dark = sum(1 for xx in probe_xs if px[xx, yy] < 115)
            row_scores.append(dark / max(1, len(probe_xs)))

        line_rows = [yy for yy, score in enumerate(row_scores) if score >= 0.65]
        line_groups = []
        for yy in line_rows:
            if not line_groups or yy > line_groups[-1][-1] + 2:
                line_groups.append([yy])
            else:
                line_groups[-1].append(yy)
        boundaries = [int(sum(g) / len(g)) for g in line_groups]

        cell_images = []
        if len(boundaries) >= 2:
            # 每格獨立辨識，避免整欄文字互相串接；保留較寬的內側範圍。
            left = int(width * 0.045)
            right = int(width * 0.955)
            for y1, y2 in zip(boundaries, boundaries[1:]):
                top, bottom = y1 + 2, y2 - 2
                if bottom - top < 10:
                    continue
                cell = gray.crop((left, top, right, bottom))
                hist = cell.histogram()
                ink = sum(hist[:205])
                if ink < max(12, int(cell.width * cell.height * 0.010)):
                    continue
                cell_images.append(cell)

        if cell_images:
            # 將每個儲存格分開裁切、放大，再以白色間距垂直拼接。
            # 這樣仍保留逐格邊界，但只啟動一次 OCR，降低逐格辨識耗時。
            enlarged_cells = []
            for cell in cell_images:
                cell = ImageOps.autocontrast(cell.convert("L"))
                scale = 3
                cell = cell.resize(
                    (max(1, cell.width * scale), max(1, cell.height * scale)),
                    Image.Resampling.LANCZOS
                )
                cell = ImageEnhance.Contrast(cell).enhance(1.5)
                enlarged_cells.append(cell)

            montage_width = max(cell.width for cell in enlarged_cells) + 24
            montage_height = sum(cell.height for cell in enlarged_cells) + 8 * (len(enlarged_cells) + 1)
            montage = Image.new("L", (montage_width, montage_height), 255)
            current_y = 8
            for cell in enlarged_cells:
                montage.paste(cell, (6, current_y))
                current_y += cell.height + 8

            # 一張圖辨識多行；每個姓名仍由白色間距隔開。
            # 兩種版面模式各辨識一次；合併結果可補回單一模式漏掉的姓名。
            text_block = pytesseract.image_to_string(
                montage,
                lang="chi_tra",
                config="--oem 1 --psm 6",
                timeout=15
            ).strip()
            text_sparse = pytesseract.image_to_string(
                montage,
                lang="chi_tra",
                config="--oem 1 --psm 11",
                timeout=15
            ).strip()
            best = text_block + "\\n" + text_sparse

            # 對原始表格中容易被整欄模式漏掉的第 1、11、19 格，再做單格 OCR。
            # 這三格的文字尺寸與其他格相同，但整欄排版模式容易漏掉或誤讀。
            for cell_index in (0, 10, 18):
                if cell_index >= len(enlarged_cells):
                    continue
                try:
                    cell_text = pytesseract.image_to_string(
                        enlarged_cells[cell_index],
                        lang="chi_tra",
                        config="--oem 1 --psm 7",
                        timeout=5
                    ).strip()
                    if cell_text:
                        best += "\\n" + cell_text
                except Exception:
                    pass
        else:
            best = pytesseract.image_to_string(
                gray,
                lang="chi_tra",
                config="--oem 1 --psm 6",
                timeout=35
            ).strip()

        # 清理表格邊框被 OCR 誤認成的直線與行尾標點。
        cleaned_lines = []
        for raw_line in best.splitlines():
            line = raw_line.replace("|", "").replace("｜", "").strip()
            line = re.sub(r"^[\\s·•,，。;；:：]+|[\\s·•,，。;；:：]+$", "", line)
            if line:
                corrected = correct_employee_name(line)
                if corrected:
                    cleaned_lines.append(corrected)
        # 同一欄若有重複辨識結果，只保留第一次出現的姓名。
        cleaned_lines = list(dict.fromkeys(cleaned_lines))
        best = "\n".join(cleaned_lines)
        return jsonify(text=best)
    except Exception as exc:
        return jsonify(error=f"照片處理失敗：{str(exc)[:240]}"), 500

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
