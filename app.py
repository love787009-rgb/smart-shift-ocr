import io
import os
import re
import difflib
import threading
from flask import Flask, request, jsonify, render_template_string
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import pytesseract

# 避免免費主機同時啟動多個 OCR 執行緒造成 CPU 爭用。
os.environ.setdefault("OMP_THREAD_LIMIT", "1")
OCR_LOCK = threading.Lock()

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
<div id="uncertainBox" hidden style="margin-top:14px">
 <b>待確認文字（只有不確定的項目需要處理）</b>
 <textarea id="uncertain" placeholder="沒有待確認項目" style="min-height:100px"></textarea>
 <button id="confirmUncertain" type="button">確認待確認姓名並加入</button>
</div>
<small>確定的員工會自動加入可排班人員；只有無法可靠比對的文字才需要主管確認。</small>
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
  const r=await fetch('/api/ocr',{method:'POST',body:fd,headers:{'Accept':'application/json'}});
  const body=await r.text();
  let j=null;
  try{j=JSON.parse(body);}catch(parseError){
   const preview=(body||'').replace(/\s+/g,' ').slice(0,160);
   if(r.status===502||r.status===503||r.status===504){
    throw new Error('辨識伺服器暫時忙碌（HTTP '+r.status+'），請等 20～30 秒再試。');
   }
   throw new Error('伺服器沒有回傳 JSON（HTTP '+r.status+'）。可能是服務暫時異常，請重新整理後再試。'+(preview?' 回應：'+preview:''));
  }
  if(!r.ok)throw new Error((j&&j.error)||('辨識失敗（HTTP '+r.status+'）'));
  result.value=j.text||'';
  const uncertainBox=document.querySelector('#uncertainBox');
  const uncertain=document.querySelector('#uncertain');
  uncertain.value=j.uncertain||'';
  uncertainBox.hidden=!uncertain.value.trim();
  const added=addNamesToPeople(result.value);
  status.textContent=(j.text||uncertain.value)
    ? `辨識完成：自動加入 ${added} 位確定姓名。${uncertain.value.trim()?'另有文字需要主管確認。':'沒有待確認項目。'}`
    : '沒有讀到可用文字，請放大照片或重新框選欄位。';
 }catch(e){status.textContent='錯誤：'+(e&&e.message?e.message:'連線失敗，請重新整理後再試。');}finally{go.disabled=!selection;}
};
document.querySelector('#copy').onclick=async()=>{
 try{await navigator.clipboard.writeText(result.value);status.textContent='已複製辨識結果。';}
 catch(e){result.select();document.execCommand('copy');status.textContent='已複製辨識結果。';}
};

const peopleList=document.querySelector('#peopleList');
const PEOPLE_KEY='smart_shift_schedulable_people_v2';
const CONFIRMED_EMPLOYEES = [
 "林源懋","羅琮愷","洪士佳","林士嵃","張益城(機)",
 "劉盈佑","羅圓德","張尉豪(北七)","林品儀(機)","陳奇泓",
 "葉慧娟","魏又新(機)","林柏宏(機)","林凱翊(機)",
 "張庭悠(金新)","蔡天賜(金新)","吳長江(金新)","艾瑞克(金新)",
 "阮國維(金新)","黃芳南(金新)",
 "彭維鈞","蕭育霖(機)","劉根豪(機)"
];
let people=[];
try{people=JSON.parse(localStorage.getItem(PEOPLE_KEY)||'[]');if(!Array.isArray(people))people=[];}catch(e){people=[];}
function savePeople(){localStorage.setItem(PEOPLE_KEY,JSON.stringify(people));renderPeople();}
function normalizePersonName(value){
 return (value||'').replace(/（.*?）|\(.*?\)/g,'').replace(/\s+/g,'').trim();
}
function addNamesToPeople(text){
 let added=0;
 const known=CONFIRMED_EMPLOYEES;
 for(const raw of (text||'').split(/\r?\n/)){
  const candidate=normalizePersonName(raw);
  if(!candidate)continue;
  const matched=known.find(name=>normalizePersonName(name)===candidate);
  if(matched&&!people.some(x=>normalizePersonName(x)===candidate)){
   people.push(matched);added++;
  }
 }
 savePeople();
 return added;
}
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
document.querySelector('#confirmUncertain').onclick=()=>{
 const lines=document.querySelector('#uncertain').value.split(/\r?\n/).map(x=>x.trim()).filter(Boolean);
 if(!lines.length){status.textContent='目前沒有待確認文字。';return;}
 let added=0;
 for(const raw of lines){
  const candidate=normalizePersonName(raw);
  const matched=CONFIRMED_EMPLOYEES.find(name=>normalizePersonName(name)===candidate);
  if(matched&&!people.some(x=>normalizePersonName(x)===candidate)){people.push(matched);added++;}
 }
 savePeople();
 status.textContent=`已加入 ${added} 位經確認的員工；不在員工名單中的文字不會加入。`;
 document.querySelector('#uncertainBox').hidden=true;
};
document.querySelector('#clearPeople').onclick=()=>{
 if(!confirm('確定清空目前瀏覽器保存的可排班人員名單？'))return;
 people=[];savePeople();status.textContent='可排班人員名單已清空。';
};
renderPeople();
status.textContent='已載入 '+people.length+' 位可排班人員。辨識到的確定姓名會自動加入。';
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
    "黃芳南(金新)",
    "彭維鈞",
    "蕭育霖(機)",
    "劉根豪(機)"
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
        "林源手": "林源懋",
        "林源恰": "林源懋",
        "張時膺": "張尉豪",
        "林辣悶": "林凱翊",
        "萊蔡娼": "葉慧娟",
        "劉有發條": "劉盈佑",
        "護士佳": "洪士佳",
        "林源括": "林源懋",
        "林濾擴": "林源懋",
        "林下紀": "林凱翊",
        "張時人": "張尉豪",
        "林濾卸": "林源懋",
        "林濾趣": "林源懋",
        "劉根廢": "劉根豪(機)",
        "禁蔡吮": "葉慧娟",
        "菊育祁": "蕭育霖(機)",
        "閩誰鈞": "彭維鈞",
        "林凱弓": "林凱翊",
        "葉蔡踢": "葉慧娟",
        "萊蔡貼": "葉慧娟",
        "林士啼": "林士嵃",
        "張時豪": "張尉豪",
        "劉發佑": "劉盈佑",
        "炬蔡同": "葉慧娟",
        "張庭盜爹新": "張庭悠",
        "棕天賜": "蔡天賜",
        "貢瑞克": "艾瑞克",
        "怒國搶": "阮國維",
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

@app.errorhandler(413)
def request_entity_too_large(_error):
    if request.path.startswith("/api/"):
        return jsonify(error="照片檔案太大，請改用較小或壓縮後的 JPG/PNG（上限 8 MB）。"), 413
    return "檔案太大，請返回頁面重新操作。", 413


@app.errorhandler(404)
def api_not_found(_error):
    if request.path.startswith("/api/"):
        return jsonify(error="找不到辨識 API，請重新整理網站；若仍發生，代表部署版本可能尚未更新。"), 404
    return "找不到頁面。", 404


@app.errorhandler(405)
def api_method_not_allowed(_error):
    if request.path.startswith("/api/"):
        return jsonify(error="辨識請求方式不正確，請重新整理後再試。"), 405
    return "不支援此請求方式。", 405


@app.errorhandler(500)
def internal_server_error(_error):
    if request.path.startswith("/api/"):
        return jsonify(error="伺服器內部發生錯誤，請稍候再試；若持續發生，請檢查 Render Logs。"), 500
    return "伺服器暫時發生錯誤，請稍後再試。", 500


@app.post("/api/ocr")
def ocr():
    if "image" not in request.files:
        return jsonify(error="沒有收到照片檔案"), 400

    # 同一個 worker 同時只執行一個 OCR，避免免費主機 CPU 爭用。
    if not OCR_LOCK.acquire(blocking=False):
        return jsonify(error="目前辨識工作較忙，請等幾秒後再試一次。"), 503

    try:
        upload = request.files["image"]
        raw_bytes = upload.read()
        if not raw_bytes:
            return jsonify(error="照片檔案是空的，請重新上傳。"), 400

        try:
            image = Image.open(io.BytesIO(raw_bytes))
            image.load()
        except Exception:
            return jsonify(error="無法讀取照片，請改用 JPG 或 PNG。"), 400

        try:
            box = tuple(float(request.form[k]) for k in ("x", "y", "w", "h"))
        except (KeyError, ValueError):
            return jsonify(error="請先在照片上框選一個直向欄位"), 400

        x, y, w, h = box
        if not (0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1 and x + w <= 1.001 and y + h <= 1.001):
            return jsonify(error="框選範圍不正確，請重新選取"), 400

        # 先把來源圖片最大邊限制在 1800px，避免超高解析度手機照片造成巨大 OCR 圖片。
        image = ImageOps.exif_transpose(image).convert("RGB")
        max_edge = 1800
        if max(image.size) > max_edge:
            ratio = max_edge / max(image.size)
            image = image.resize(
                (max(1, int(image.width * ratio)), max(1, int(image.height * ratio))),
                Image.Resampling.LANCZOS
            )

        img = prepare_crop(image, box)
        gray = ImageOps.autocontrast(img.convert("L"))
        width, height = gray.size
        px = gray.load()

        # 逐列掃描找橫線；先限制寬度，避免每列做大量像素運算。
        if width > 700:
            ratio = 700 / width
            scan = gray.resize((700, max(1, int(height * ratio))), Image.Resampling.BILINEAR)
        else:
            scan = gray
        sw, sh = scan.size
        spx = scan.load()
        probe_xs = range(0, sw, max(1, sw // 500))
        row_scores = []
        for yy in range(sh):
            dark = sum(1 for xx in probe_xs if spx[xx, yy] < 115)
            row_scores.append(dark / max(1, len(probe_xs)))

        # 將掃描座標換回原圖座標。
        y_scale = height / max(1, sh)
        line_rows = [int(yy * y_scale) for yy, score in enumerate(row_scores) if score >= 0.65]
        line_groups = []
        for yy in line_rows:
            if not line_groups or yy > line_groups[-1][-1] + max(2, int(y_scale * 2)):
                line_groups.append([yy])
            else:
                line_groups[-1].append(yy)
        boundaries = [int(sum(g) / len(g)) for g in line_groups]

        cell_images = []
        if len(boundaries) >= 2:
            left = int(width * 0.045)
            right = int(width * 0.955)
            for y1, y2 in zip(boundaries, boundaries[1:]):
                top, bottom = y1 + 2, y2 - 2
                if bottom - top < 8:
                    continue
                cell = gray.crop((left, top, right, bottom))
                hist = cell.histogram()
                dark_ink = sum(hist[:220])
                very_dark_ink = sum(hist[:175])
                # 用較寬鬆的雙門檻保留淡字/低對比格子；後續 OCR 白名單會排除非姓名。
                min_area = cell.width * cell.height
                if (
                    dark_ink >= max(10, int(min_area * 0.006))
                    or very_dark_ink >= max(6, int(min_area * 0.0025))
                ):
                    cell_images.append(cell)

        if cell_images:
            # 固定版型下逐格辨識：每格獨立 OCR，避免拼接後文字跨格混讀。
            # 先跑快速 PSM 7；只有空白或無法校正的格子才使用 PSM 8/10/13 補讀。
            cell_texts = []
            uncertain_texts = []
            for cell in cell_images[:40]:
                base_cell = ImageOps.autocontrast(cell.convert("L"))
                enlarged = base_cell.resize(
                    (max(1, base_cell.width * 3), max(1, base_cell.height * 3)),
                    Image.Resampling.LANCZOS
                )
                enlarged = ImageEnhance.Contrast(enlarged).enhance(1.35)

                raw_cell = ""
                corrected = ""

                # 第一輪：原始灰階放大圖。
                try:
                    raw_cell = pytesseract.image_to_string(
                        enlarged,
                        lang="chi_tra",
                        config="--oem 1 --psm 7",
                        timeout=3
                    ).strip()
                except RuntimeError:
                    raw_cell = ""
                corrected = correct_employee_name(raw_cell) if raw_cell else ""

                # 第二輪：只對第一輪未能確認的格子，嘗試銳化與二值化影像。
                # 不使用固定格號，也不把低信心文字直接猜成姓名。
                if not corrected:
                    variants = [
                        ImageEnhance.Sharpness(enlarged).enhance(1.8),
                        enlarged.point(lambda px: 255 if px > 165 else 0)
                    ]
                    for variant in variants:
                        try:
                            alt = pytesseract.image_to_string(
                                variant,
                                lang="chi_tra",
                                config="--oem 1 --psm 7",
                                timeout=2
                            ).strip()
                        except RuntimeError:
                            continue
                        candidate = correct_employee_name(alt) if alt else ""
                        if candidate:
                            raw_cell = alt
                            corrected = candidate
                            break
                        if alt and not raw_cell:
                            raw_cell = alt

                # 第三輪：對仍未確認的格子，改用不同版面模式。
                if not corrected:
                    for mode in (6, 11, 10):
                        try:
                            alt = pytesseract.image_to_string(
                                enlarged,
                                lang="chi_tra",
                                config=f"--oem 1 --psm {mode}",
                                timeout=2
                            ).strip()
                        except RuntimeError:
                            continue
                        candidate = correct_employee_name(alt) if alt else ""
                        if candidate:
                            raw_cell = alt
                            corrected = candidate
                            break
                        if alt and (not raw_cell or len(alt.strip()) > len(raw_cell.strip())):
                            raw_cell = alt

                if corrected:
                    cell_texts.append(corrected)
                elif raw_cell:
                    uncertain_texts.append(re.sub(r"\\s+", "", raw_cell))
                else:
                    # 已通過非空白像素篩選但 OCR 沒讀出文字，不靜默略過。
                    uncertain_texts.append("（有內容的格子無法辨識，請核對原表）")
            best = "\n".join(cell_texts)
        else:
            # 沒偵測到格線時，仍限制單次 OCR 的圖片尺寸與時間。
            fallback = gray
            if fallback.width * fallback.height > 1_800_000:
                ratio = (1_800_000 / (fallback.width * fallback.height)) ** 0.5
                fallback = fallback.resize(
                    (max(1, int(fallback.width * ratio)), max(1, int(fallback.height * ratio))),
                    Image.Resampling.LANCZOS
                )
            best = pytesseract.image_to_string(
                fallback,
                lang="chi_tra",
                config="--oem 1 --psm 6",
                timeout=18
            ).strip()

        cleaned_lines = []
        for raw_line in best.splitlines():
            line = raw_line.replace("|", "").replace("｜", "").strip()
            line = re.sub(r"^[\s·•,，。;；:：]+|[\s·•,，。;；:：]+$", "", line)
            if line:
                corrected = correct_employee_name(line)
                if corrected:
                    cleaned_lines.append(corrected)

        cleaned_lines = list(dict.fromkeys(cleaned_lines))
        uncertain_lines = list(dict.fromkeys(
            line for line in (uncertain_texts if cell_images else [])
            if line and line not in cleaned_lines
        ))
        return jsonify(
            text="\n".join(cleaned_lines),
            uncertain="\n".join(uncertain_lines),
            cells_detected=len(cell_images)
        )

    except RuntimeError as exc:
        message = str(exc)
        if "timeout" in message.lower():
            return jsonify(error="這張照片處理時間較長，請重新框選姓名欄，或改用較清晰、較小的照片再試。"), 503
        return jsonify(error=f"照片處理失敗：{message[:180]}"), 500
    except Exception as exc:
        return jsonify(error=f"照片處理失敗：{str(exc)[:180]}"), 500
    finally:
        OCR_LOCK.release()

@app.get("/health")
def health():
    return jsonify(status="ok")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "10000")))
