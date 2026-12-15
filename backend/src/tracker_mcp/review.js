'use strict';
const $ = id => document.getElementById(id);
const value = id => $(id).value.trim();
const num = id => $(id).valueAsNumber;
const viewer = $('viewer'), image = $('image'), overlay = $('overlay');
let video, draftKey, frame = 0, target = 0, frameJob = 0, revision = 0;
let anchors = [], rows = [], keys = [], corners = [], camera, planeFrame, origin, line = [];
let undo = [], flags = [], drag, busy = false, zoom = false, frameReady = false;
const settings = ['trackName','start','end','step','method','degree','unit','length','planeWidth','planeHeight',
    'pointSigma','originSigma','scaleSigma','angleSigma','fpsSigma'];
const defaults = Object.fromEntries(settings.map(id => [id, value(id)]));
function say(text, problem = false) {
    $('status').textContent = text;
    $('status').classList.toggle('bad', problem);
}
function action(fn) {
    return async event => {
        try { await fn(event); }
        catch (error) { say(error.message, true); }
    };
}
async function request(route, data, binary = false) {
    const response = await fetch(route, {method:'POST', body: data instanceof File ? data : JSON.stringify({session:video?.session, ...data})});
    if (!response.ok) throw Error((await response.json()).error);
    return binary ? response.blob() : response.json();
}
function closeSession(v) {
    if (v) navigator.sendBeacon("/close", JSON.stringify({session:v.session}));
}
window.addEventListener('pagehide', event => { if (!event.persisted) closeSession(video); });
function snapshot() {
    return {draftKey, anchors, keys, corners, camera, planeFrame, origin, line, frame,
        settings:Object.fromEntries(settings.map(id => [id, value(id)]))};
}
function save() {
    if (!video) return;
    try {
        localStorage.setItem(draftKey, JSON.stringify(snapshot()));
        $('draftState').textContent = '标点与标定已自动保存。重新载入同一视频可恢复。';
    } catch {
        $('draftState').textContent = '浏览器存储空间不足，请下载标点备份。';
    }
}
function restore(data) {
    if (data.draftKey !== draftKey || !Array.isArray(data.anchors) || !Array.isArray(data.corners) || !Array.isArray(data.keys))
        throw Error('备份与视频不匹配。');
    if (data.anchors.some(a => typeof a.track !== 'string' || !Number.isInteger(a.frame) || a.frame < 0 || a.frame >= video.frame_count ||
        !Number.isFinite(a.x_px) || !Number.isFinite(a.y_px) || a.x_px < 0 || a.y_px < 0 || a.x_px >= video.width_px || a.y_px >= video.height_px))
        throw Error('备份含无效帧或坐标。');
    ({anchors, keys, corners, camera, planeFrame, origin, line} = data);
    for (const id of settings) $(id).value = data.settings[id] ?? defaults[id];
    $('mode').value = 'mark';
    rows = data.rows || [];
    invalidate();
    refresh();
    show(data.frame || 0);
}
function checkpoint() {
    if (!video) return;
    undo.push({...structuredClone(snapshot()), rows});
    if (undo.length > (anchors.length > 1000 ? 5 : 40)) undo.shift();
}
function invalidate() {
    revision++;
    $('plot').textContent = '选定轨迹和标定后，点击「计算当前轨迹」。';
}
function changed(clearRows = false) {
    if (clearRows) rows = [];
    invalidate();
    refresh();
    save();
}
function requireVideo() { if (!video) throw Error('请先载入视频。'); }
async function fingerprint(file) {
    const size = 65536;
    const parts = [file.slice(0, size), file.slice(Math.floor(file.size/2), Math.floor(file.size/2)+size), file.slice(-size)];
    const digest = await crypto.subtle.digest('SHA-256', await new Blob(parts).arrayBuffer());
    return 'tracker:v1:' + file.size + ':' + Array.from(new Uint8Array(digest)).join('-');
}
$('file').onchange = action(async () => {
    const file = $('file').files[0];
    if (!file) return;
    $('file').disabled = true;
    $('file').value = '';
    say('正在读取视频…');
    try {
        const id = await fingerprint(file);
        const info = await request('/upload?name=' + encodeURIComponent(file.name), file);
        closeSession(video);
        video = info;
        draftKey = id;
        frameReady = false;
        image.hidden = true;
        $('empty').hidden = true;
        undo = [];
        zoom = false;
        viewer.classList.remove('zoom');
        $('zoom').textContent = '像素放大';
        $('zoom').setAttribute('aria-pressed', 'false');
        const last = info.frame_count - 1;
        for (const key of ['seek','jump','start','end']) $(key).max = last;
        $('videoMeta').textContent = info.name + '  ·  ' + info.width_px + ' × ' + info.height_px + '  ·  ' + (info.fps?.toFixed(3) || '未知') + ' fps  ·  ' + info.frame_count + ' 帧';
        const blank = {draftKey, anchors:[], keys:[], corners:[], line:[], settings:{...defaults, end:Math.min(5000,last)}};
        let message = '在画面上点击目标中心，然后开始追踪。';
        try {
            const draft = localStorage.getItem(draftKey);
            restore(draft ? JSON.parse(draft) : blank);
            if (draft) message = '已恢复标点与标定，可重新追踪。';
        } catch {
            restore(blank);
            message = '无法读取自动草稿，可手动导入备份。';
        }
        say([message, ...(info.warnings || [])].join(' '));
    } finally { $('file').disabled = false; }
});
function show(index) {
    if (!video || !Number.isFinite(index)) return;
    clearTimeout(seekTimer);
    target = Math.max(0, Math.min(video.frame_count-1, Math.round(index)));
    frameReady = false;
    const job = ++frameJob, next = new Image(), requested = target;
    next.onload = () => {
        if (job !== frameJob) return;
        frame = requested;
        image.src = next.src;
        image.hidden = false;
        image.style.width = zoom ? (2 * video.width_px) + 'px' : '';
        frameReady = true;
        $('jump').value = $('seek').value = frame;
        $('frameText').textContent = '帧 ' + frame + ' / ' + (video.frame_count-1) + (video.fps ? '  ' + (frame/video.fps).toFixed(3)+' s' : '');
        draw();
    };
    next.onerror = () => { if (job === frameJob) say('视频帧读取失败，请重新选择视频或换帧。',true); };
    next.src = '/frame?session=' + video.session + '&frame=' + requested + '&full=' + Number(zoom);
}
image.onload = draw;
new ResizeObserver(draw).observe(image);
$('prev').onclick = () => show(target-1);
$('next').onclick = () => show(target+1);
let seekTimer;
$('seek').oninput = () => {
    clearTimeout(seekTimer);
    frameReady = false;
    frameJob++;
    seekTimer = setTimeout(() => show(num('seek')), 65);
};
$('jump').onchange = () => show(num('jump'));
$('zoom').onclick = () => {
    if (!video) return;
    zoom = !zoom;
    viewer.classList.toggle('zoom',zoom);
    $('zoom').textContent = zoom ? '适应窗口' : '像素放大';
    $('zoom').setAttribute('aria-pressed',String(zoom));
    show(frame);
};
function draw() {
    overlay.replaceChildren();
    if (!frameReady) return;
    const r = image.getBoundingClientRect(), v = viewer.getBoundingClientRect();
    overlay.style.left = (r.left-v.left+viewer.scrollLeft)+'px';
    overlay.style.top = (r.top-v.top+viewer.scrollTop)+'px';
    function mark(x,y,label,kind) {
        const dot = document.createElement('div');
        dot.className = 'mark ' + kind;
        dot.style.left = x*r.width/video.width_px+'px';
        dot.style.top = y*r.height/video.height_px+'px';
        const tag = document.createElement('span');
        tag.textContent = label;
        dot.append(tag);
        overlay.append(dot);
    }
    for (const a of anchors) if (a.frame === frame) mark(a.x_px,a.y_px,a.track,'anchor');
    for (const a of rows) if (a.frame === frame && a.status !== 'anchor' && a.x_px != null) mark(a.x_px,a.y_px,a.track,a.status);
    if (origin) mark(...origin,'O','cal');
    line.forEach((p,i) => mark(...p,i ? '+x' : 'A','cal'));
    corners.forEach((p,i) => mark(...p,String(i+1),'cal'));
}
function coords(e) {
    const r = image.getBoundingClientRect();
    return [Math.max(0,Math.min(video.width_px-1,(e.clientX-r.left)*video.width_px/r.width)),
        Math.max(0,Math.min(video.height_px-1,(e.clientY-r.top)*video.height_px/r.height))];
}
image.onpointerdown = e => {
    if (!frameReady || e.button !== 0) return;
    image.setPointerCapture(e.pointerId);
    const [x,y] = coords(e);
    const near = anchors.find(a => a.frame === frame && Math.hypot(a.x_px-x,a.y_px-y)*image.width/video.width_px < 10);
    drag = {job:frameJob, near, clientX:e.clientX, clientY:e.clientY};
};
image.onpointercancel = () => drag = null;
image.onpointerup = action(e => {
    if (!drag || drag.job !== frameJob || !frameReady) return;
    const [x,y] = coords(e), mode = value('mode');
    const move = drag.near && Math.hypot(drag.clientX-e.clientX,drag.clientY-e.clientY)>3;
    const track = move ? drag.near.track : value('trackName');
    drag = null;
    if (mode === 'mark' && !track) throw Error('请填写轨迹名称。');
    if (mode === 'plane' && corners.length && planeFrame !== frame) throw Error('四个角点请在同一帧选择。');
    checkpoint();
    if (mode === 'mark') {
        $('trackName').value = track;
        anchors = anchors.filter(a => a.frame !== frame || a.track !== track);
        anchors.push({track, frame, x_px:x, y_px:y});
        if (anchors.length === 1) $('start').value = frame;
        if (frame > num('end')) $('end').value = frame;
        anchors.sort((a,b) => a.frame-b.frame);
        changed(true);
        say(track + '  ·  (' + x.toFixed(1) + ', ' + y.toFixed(1) + ') px');
        if ($('advance').checked && !move) show(frame+Number(value("stride")));
        return;
    }
    if (mode === 'origin') origin = [x,y];
    if (mode === 'scale') line.push([x,y]);
    if (mode === 'plane') { corners.push([x,y]); planeFrame = frame; }
    if (mode === 'origin' || (mode === 'scale' && line.length === 2) || (mode === 'plane' && corners.length === 4)) {
        $('mode').value = 'mark';
        say(mode === 'plane' ? '已选择四角，计算时优先使用平面标定。' : '请检查长度与单位，然后保存当前帧标定。');
    } else say(mode === 'plane' ? '下一角点：' + ['左上','右上','右下','左下'][corners.length] : '点击尺度线终点（+x）。');
    changed();
});
function selectMode(mode) {
    $('mode').value = mode;
    if (mode === 'plane' || mode === 'scale') {
        checkpoint();
        if (mode === 'plane') corners = [];
        else line = [];
        changed();
    }
    say({mark:'点击目标中心。',scale:'点击尺度线起点。',origin:'点击坐标原点。',plane:'依次点击左上、右上、右下、左下。'}[mode]);
}
$('mode').onchange = () => selectMode(value('mode'));
for (const mode of ['origin','plane','scale']) $(mode).onclick = () => selectMode(mode);
$('undo').onclick = () => { if (undo.length) { restore(undo.pop()); save(); } };
document.addEventListener('keydown', e => {
    if (['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)) return;
    if (e.ctrlKey && e.key.toLowerCase() === 'z') { e.preventDefault(); $('undo').click(); }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') { e.preventDefault(); show(target+(e.key === 'ArrowLeft' ? -1 : 1)); }
});

function listItem(parent, label, onSelect, onDelete, title = '') {
    const item = document.createElement('div');
    const button = document.createElement('button');
    button.textContent = label;
    button.title = title;
    button.onclick = onSelect;
    item.append(button);
    if (onDelete) {
        const remove = document.createElement('button');
        remove.textContent = '删除';
        remove.onclick = onDelete;
        item.append(remove);
    }
    parent.append(item);
}
function choose(a) {
    $('trackName').value = a.track;
    invalidate();
    show(a.frame);
}
const reasonText = {
    motion_conflict:'图像匹配偏离标点，请缩短间隔',stationary_candidate:'可能跟到了静止背景',
    motion_uncertain:'偏离预测轨迹',reacquisition_unverified:'重捕获待确认',ambiguous_match:'存在相似目标',
    template_texture_low:'纹理不足',template_similarity_low:'外观相似度低',possible_scene_change:'可能切换场景',
    forward_backward_failed:'光流无法回溯',forward_backward_error_high:'光流往返偏差大',optical_flow_error_high:'光流残差大'
};
function refresh() {
    for (const id of ['trackNames','anchors','flags','keyframes']) $(id).replaceChildren();
    for (const name of new Set(anchors.map(a => a.track))) $('trackNames').append(new Option(name,name));
    for (const a of anchors.filter(a => a.track === value("trackName")).slice(0, 250)) {
        const label = a.track + ' · 帧 ' + a.frame + ' (' + a.x_px.toFixed(1) + ', ' + a.y_px.toFixed(1) + ')';
        listItem($('anchors'),label,() => choose(a),() => {
            checkpoint();
            anchors = anchors.filter(item => item !== a);
            changed(true);
        });
    }
    for (const k of keys) {
        listItem($('keyframes'),'帧 ' + k.frame + ' · ' + k.pixels_per_unit.toFixed(3) + ' px/' + k.unit,() => show(k.frame),() => {
            checkpoint();
            keys = keys.filter(item => item !== k);
            changed();
        });
    }
    flags = rows.filter(a => ['review','lost'].includes(a.status));
    $('statistics').textContent = rows.length ? '共 ' + rows.length + ' 条记录，待复核或丢失 ' + flags.length + ' 条' : '';
    for (const a of flags.slice(0,60)) {
        const label = a.track + ' · 帧 ' + a.frame + (a.status === 'lost' ? ' 丢失 ' : ' 复核 ') + (reasonText[a.reason] || a.reason || '');
        listItem($('flags'),label,() => choose(a),null,a.reason);
    }
    $('planeState').textContent = '角点 ' + corners.length + '/4' + (camera ? '，已载入相机参数' : '') + (corners.length === 4 ? '。以左下为原点，+y 向上。点位误差按校正后像素计。' : '');
    for (const id of ['prevFlag','nextFlag']) $(id).disabled = !flags.length;
    $('undo').disabled = !undo.length;
    draw();
}
$('prevFlag').onclick = () => choose(flags.findLast(a => a.frame < frame) || flags.at(-1));
$('nextFlag').onclick = () => choose(flags.find(a => a.frame > frame) || flags[0]);
$('clearPlane').onclick = () => { checkpoint(); corners = []; $('mode').value = 'mark'; changed(); };
$('clearCamera').onclick = () => { checkpoint(); camera = null; $('camera').value = ''; changed(); };
$('camera').onchange = action(async () => {
    requireVideo();
    const current = video;
    const data = JSON.parse(await $('camera').files[0].text());
    if (current !== video) return;
    const params = data.camera || data;
    if (!params.matrix || !params.distortion) throw Error('相机 JSON 需要 matrix 与 distortion。');
    checkpoint();
    camera = params;
    changed();
});
$('saveCal').onclick = action(async () => {
    requireVideo();
    if (line.length !== 2 || !frameReady) throw Error('先在画面上点选尺度线两端。');
    const unit = value('unit');
    if (keys.some(k => k.frame !== frame && k.unit !== unit && k.unit !== 'px')) throw Error('多帧标定需要统一单位。');
    const v = revision;
    const result = await request('/calibration',{frame,origin:origin || line[0],p1:line[0],p2:line[1],length:num('length'),unit});
    if (v !== revision || frame !== result.frame) return;
    checkpoint();
    keys = keys.filter(k => k.frame !== result.frame && (unit === 'px' || k.unit !== 'px'));
    keys.push({...result,unit});
    changed();
    const pixels = result.pixels_per_unit * num('length');
    say('尺度线 ' + pixels.toFixed(1) + ' px。两端各有 1 px 独立标准差时，相对尺度误差约 ' + (Math.SQRT2*100/pixels).toFixed(2) + '%。');
});
function calibration() {
    return keys.length ? {unit:keys[0].unit,keyframes:keys} : null;
}
function geometry() {
    if (!corners.length && !camera) return null;
    if (corners.length !== 4) throw Error('请补齐四角，或清除角点及相机参数。');
    return {corners,width:num('planeWidth'),height:num('planeHeight'),unit:value('unit'),camera};
}
for (const id of settings) $(id).addEventListener('change',() => changed(['start','end','step','method'].includes(id)));
function rangeAnchors() {
    requireVideo();
    if (!['start','end','step'].every(id => $(id).checkValidity() && Number.isInteger(num(id))) || num('end') < num('start'))
        throw Error('请检查起始、末帧和步长。');
    const selected = anchors.filter(a => a.frame >= num('start') && a.frame <= num('end'));
    if (!selected.length) throw Error('请在所选范围内标记目标。');
    return selected;
}
function useRows(data) {
    rows = data;
    changed();
    say('已生成 ' + rows.length + ' 条轨迹记录。' + (flags.length ? '请检查疑点，补点后重新追踪。' : '可导出或计算当前轨迹。'));
}
$('manual').onclick = action(() => useRows(rangeAnchors().map(a => ({...a,t_s:video.fps ? a.frame/video.fps : null,status:'anchor',reason:'manual'}))));
async function calculate(id, work) {
    if (busy) return;
    busy = true;
    const button = $(id), label = button.textContent;
    button.disabled = true;
    button.textContent = '计算中…';
    try { await work(revision); }
    finally { button.disabled = false; button.textContent = label; busy = false; }
}
$('track').onclick = action(() => calculate('track',async v => {
    const selected = rangeAnchors();
    const initial = new Set(selected.filter(a => a.frame === num('start')).map(a => a.track));
    if (selected.some(a => !initial.has(a.track)))
        throw Error('请在起始帧为每条轨迹标点，或调整起始帧。');
    say('正在追踪，修改锚点会使本次结果失效。');
    const result = await request('/track',{anchors:selected,start:num('start'),end:num('end'),step:num('step'),method:value('method')});
    if (v !== revision) return say('参数已变化，请重新追踪。');
    useRows(result.rows);
    if (flags.some(a => a.reason === 'motion_conflict'))
        say('多次匹配偏离标点。这条轨迹的自动补点已暂停，请缩短标点间隔，或改选更清晰的特征。',true);
    else if (selected.length === initial.size && num('end') > num('start'))
        say('只有起始标点，容易跟到背景。请检查中间帧和末帧，补点后重新追踪。',true);
    if (result.decode_failed_at_frame != null) say('解码在第 ' + result.decode_failed_at_frame + ' 帧中断，仅得到部分轨迹。',true);
}));
$('analyze').onclick = action(() => calculate('analyze',async v => {
    const selected = rows.filter(a => a.track === value('trackName'));
    if (!selected.length) throw Error('请先追踪或使用手动点，并选定轨迹。');
    const plane = geometry();
    if (!keys.length && !plane) throw Error('请先保存尺度标定或完成四角标定。');
    const result = await request('/analysis',{rows:selected, calibration:calibration(), geometry:plane,
        point_sigma:num('pointSigma'),origin_sigma:num('originSigma'),scale_sigma:num('scaleSigma'),angle_sigma:num('angleSigma'),
        fps_sigma:num('fpsSigma'),degree:num('degree')});
    if (v !== revision) return;
    $('plot').replaceChildren();
    window.renderPlot($('plot'), result, show);
    say('拟合 ' + result.sample_count + ' 帧，排除 ' + result.discarded_review_or_lost + ' 条。95% 区间仅反映输入的误差模型。');
    $('plot').scrollIntoView({block:'nearest'});
}));
function download(blob, name) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
}
for (const type of ['csv','trk']) $(type).onclick = action(async () => {
    if (!rows.length) throw Error('请先追踪或使用手动点。');
    const name = video.name;
    const plane = corners.length || camera;
    const dynamic = keys.some(k => ['angle_deg','xorigin_px','yorigin_px','pixels_per_unit'].some(field => k[field] !== keys[0][field]));
    if (type === 'trk' && dynamic && !plane) throw Error('当前标定随帧变化。请导出轨迹 CSV，或保留一个标定后再导出 .trk。');
    const blob = await request(type === 'csv' ? '/export' : '/trk',{rows,name,calibration:plane ? null : calibration(),geometry:type === 'csv' ? geometry() : null},true);
    download(blob,name.replace(/\.[^.]+$/,'') + '-轨迹.' + type);
    if (type === 'trk') say('请将工程与原视频放在同一目录。' + (plane ? '工程只含原像素标点，平面校正结果请导出 CSV。' : ''));
});
$('saveDraft').onclick = action(() => {
    requireVideo();
    download(new Blob([JSON.stringify(snapshot())], {type:'application/json'}),video.name + '.json');
});
$('loadDraft').onclick = () => $('draftFile').click();
$('draftFile').onchange = action(async () => {
    requireVideo();
    const file = $('draftFile').files[0];
    $('draftFile').value = '';
    const data = JSON.parse(await file.text());
    checkpoint();
    restore(data);
    save();
    say('已导入标点和标定。');
});
refresh();

$('importTrk').onclick = action(() => { requireVideo(); $('projectFile').click(); });
$('projectFile').onchange = action(async () => {
    const file = $('projectFile').files[0];
    $('projectFile').value = '';
    requireVideo();
    const current = revision;
    const data = await request('/project',file);
    if (current !== revision) return;
    checkpoint();
    const first = data.anchors[0], last = data.anchors.at(-1);
    restore({...snapshot(), ...data, frame:first.frame, origin:null, line:[], corners:[], camera:null,
        settings:{...snapshot().settings, trackName:first.track, start:first.frame, end:last.frame, unit:data.keys[0]?.unit || 'm'}});
    save();
    useRows(anchors.map(a => ({...a,t_s:video.fps ? a.frame/video.fps : null,status:'anchor',reason:'project'})));
    say('已导入 ' + anchors.length + ' 个工程标记。时间采用当前视频帧率。' + (keys[0]?.unit === 'px' ? '工程比例为 1，暂按像素计算。请用已知长度重新标定。' : keys.length ? '已载入固定标定。' : '请检查视频对齐并重新标定。'));
});
