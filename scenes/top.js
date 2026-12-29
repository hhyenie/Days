/* 장면: 탑뷰 도로 (기존 start2.html 애니메이션)
   정지: 파란선 없이 멈춘 차와 도로, 후미등 빨간 빛무리.
   탭: 파란선이 아래→위로 자라난 뒤 도로 가속. 전송 성공: 차와 파란선이
   위로 빠져나가고 도로만 달리다 내비가 열린다. 완료 후 탭: 점선이 서서히
   멈추고 차가 아래에서 올라와 제자리에 위치한다 (파란선 없음). */
'use strict';

const CSS = `
.scene-top .stage{position:absolute;inset:0;background:linear-gradient(to bottom,#090c12 0%,#0d1118 45%,#070a10 100%);overflow:hidden}
.scene-top .road{position:absolute;inset:0;width:100%;height:100%;display:block;z-index:0}
.scene-top .car{position:absolute;left:50%;top:61%;height:46.5vh;width:auto;transform:translate(-50%,-50%);z-index:1;
pointer-events:none;filter:drop-shadow(0 2px 6px rgba(0,0,0,.85));will-change:transform;
transition:transform 1.1s cubic-bezier(.55,.06,.85,.36)}
.scene-top.exiting .car{transform:translate(-50%,calc(-50% - 88vh)) scale(.94)}
/* 예비 동작(anticipation): 0.26초(24%) 아래로 8%(=3.72vh) 눌러앉았다가, 0.84초(76%) 위로 폭발 가속해 화면 밖으로 */
@media (prefers-reduced-motion:no-preference){
  .scene-top.exiting .car{animation:topCarExit 1.1s both}
}
@keyframes topCarExit{
  0%{transform:translate(-50%,-50%) scale(1);animation-timing-function:cubic-bezier(.61,1,.88,1)}
  24%{transform:translate(-50%,calc(-50% + 3.72vh)) scale(1);animation-timing-function:cubic-bezier(.32,0,.67,0)}
  100%{transform:translate(-50%,calc(-50% - 88vh)) scale(.94)}
}
.scene-top.below .car{transition:none;transform:translate(-50%,calc(-50% + 88vh)) scale(.94)}
.scene-top.returning .car{transition:transform 1.4s cubic-bezier(.22,.61,.36,1);transform:translate(-50%,-50%)}
.scene-top .shade{position:absolute;inset:0;z-index:2;pointer-events:none;
background:
 radial-gradient(115% 62% at 50% 46%,rgba(0,0,0,0) 46%,rgba(0,0,0,.28) 80%,rgba(5,7,12,.72) 100%),
 linear-gradient(to bottom,rgba(5,8,13,.5) 0%,rgba(5,8,13,0) 13%,rgba(5,8,13,0) 66%,rgba(5,8,13,.8) 88%,#070b14 100%)}
.scene-top .dot{position:absolute;left:50%;top:61%;width:16px;height:16px;transform:translate(-50%,-50%);z-index:6;
border-radius:50%;background:#fff;pointer-events:none;transition:opacity .3s ease;
box-shadow:0 0 0 6px rgba(255,255,255,.16),0 0 22px rgba(255,255,255,.6),0 0 38px rgba(110,170,255,.65)}
.scene-top .dot::before,.scene-top .dot::after{content:"";position:absolute;left:50%;top:50%;width:16px;height:16px;box-sizing:border-box;transform:translate(-50%,-50%);
border-radius:50%;border:1.5px solid rgba(255,255,255,.8);animation:topPulse 2.6s cubic-bezier(.22,.61,.36,1) infinite}
.scene-top .dot::after{animation-delay:-1.3s}
@keyframes topPulse{0%{transform:translate(-50%,-50%) scale(1);opacity:.85}70%{transform:translate(-50%,-50%) scale(4.4);opacity:0}100%{transform:translate(-50%,-50%) scale(4.4);opacity:0}}
.scene-top .touch-label{position:absolute;left:50%;top:calc(61% + 38px);transform:translate(-50%,-50%);z-index:6;
pointer-events:none;transition:opacity .3s ease;
font-size:15px;font-weight:700;letter-spacing:.01em;color:#fff;white-space:nowrap;
padding:8px 15px;border-radius:999px;background:rgba(7,11,20,.6);border:1px solid rgba(255,255,255,.24);
-webkit-backdrop-filter:blur(8px);backdrop-filter:blur(8px);text-shadow:0 1px 4px rgba(0,0,0,.5)}
.scene-top.driving .dot,.scene-top.driving .touch-label{opacity:0}
@media (prefers-reduced-motion:reduce){
  .scene-top .dot::before,.scene-top .dot::after{animation:none;opacity:0}
  .scene-top .car,.scene-top .dot,.scene-top .touch-label{transition:none}
}
`;

const HTML = `
<div class="stage" aria-hidden="true">
  <canvas class="road"></canvas>
  <img class="car" src="start2_top_passport.webp?v=1" alt="" width="499" height="1100" decoding="async" fetchpriority="high">
  <div class="shade"></div>
</div>
<span class="dot scene-touch"></span>
<span class="touch-label scene-touch">운전을 시작합니다</span>
`;

export function preloadAssets() {
  const img = new Image();
  img.src = 'start2_top_passport.webp?v=1';
}

export function create(coreCtx) {
  const reduced = coreCtx.reduced;
  let root = null;
    /* ══ 탑뷰 도로 캔버스 (대기 중 정지, 탭하면 가속 스크롤) ══ */
    var cv = null, ctx = null, carEl = null, labelEl = null;
    var ctxLost = false, recoverTimer = 0, recoverTries = 0;
    function initCanvas() {
      cv = root.querySelector('.road');
      carEl = root.querySelector('.car');
      labelEl = root.querySelector('.touch-label');
      bindCanvas();
      try { ctx = cv ? cv.getContext('2d') : null; } catch (e) { ctx = null; }
    }
    function bindCanvas() {
      if (!cv) return;
      cv.addEventListener('contextlost', onContextLost);
      cv.addEventListener('contextrestored', onContextRestored);
    }
    function onContextLost(e) {
      if (e && e.cancelable) e.preventDefault();
      ctxLost = true;
      scheduleRecover();
    }
    function onContextRestored() {
      ctxLost = false;
      if (recoverTimer) { clearTimeout(recoverTimer); recoverTimer = 0; }
      noisePat = null;
      laneSprites = [];
      if (cv) { cv.width = 0; cv.height = 0; } /* 새 백킹 스토어 확보 → measure()가 크기와 스프라이트를 다시 잡는다 */
      scheduleRedraw();
    }
    /* Android Chrome이 GPU 메모리 회수 등으로 2D 캔버스 컨텍스트를 잃으면
       캔버스 자리에 깨진 아이콘(찡그린 얼굴)이 남는다. 새 <canvas>로 갈아 끼워 복구한다 */
    function recreateCanvas() {
      if (!root || !root.isConnected) return;
      var old = root.querySelector('.road');
      var nc = document.createElement('canvas');
      nc.className = 'road';
      if (old && old.parentNode) {
        old.removeEventListener('contextlost', onContextLost);
        old.removeEventListener('contextrestored', onContextRestored);
        old.parentNode.replaceChild(nc, old);
      } else {
        var stage = root.querySelector('.stage');
        if (!stage) return;
        stage.insertBefore(nc, stage.firstChild);
      }
      cv = nc;
      bindCanvas();
      ctx = null;
      noisePat = null;
      laneSprites = [];
      ctxLost = false;
      try { ctx = cv.getContext('2d'); } catch (e) { ctx = null; }
      if (!ctx) {
        ctxLost = true;
        recoverTries++;
        if (recoverTries <= 8) scheduleRecover(400 * recoverTries);
        return;
      }
      recoverTries = 0;
      measure();
      draw();
    }
    function scheduleRecover(delay) {
      if (recoverTimer) return;
      recoverTimer = setTimeout(function () {
        recoverTimer = 0;
        if (!root || !root.isConnected) return;
        recreateCanvas();
      }, delay || 60);
    }
    function canvasBroken() {
      if (!cv || !cv.isConnected) return true;
      if (ctxLost || !ctx) return true;
      try {
        if (ctx.canvas !== cv) return true;
        if (typeof ctx.isContextLost === 'function' && ctx.isContextLost()) return true;
      } catch (e) { return true; }
      return false;
    }
    var W = 0, H = 0, DPR = 1, G = {};
    var noisePat = null;
    var laneSprites = [];
    var anim = { active: false, raf: 0, last: 0, t0: 0, speed: 0, scroll: 0, boost: 0, sheen: 0,
      exitT0: 0, stopT0: 0, stopFromSpeed: 0, stopFromBoost: 0, returnT0: 0, restartAt: 0,
      blue: 'hidden', blueT0: 0 }; /* blue: hidden | appearing | on | retracting */

    function roundRectPath(x, y, w, h, r) {
      r = Math.min(r, w / 2, h / 2);
      ctx.beginPath();
      ctx.moveTo(x + r, y);
      ctx.lineTo(x + w - r, y);
      ctx.quadraticCurveTo(x + w, y, x + w, y + r);
      ctx.lineTo(x + w, y + h - r);
      ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
      ctx.lineTo(x + r, y + h);
      ctx.quadraticCurveTo(x, y + h, x, y + h - r);
      ctx.lineTo(x, y + r);
      ctx.quadraticCurveTo(x, y, x + r, y);
      ctx.closePath();
    }

    function makeNoise() {
      var n = document.createElement('canvas');
      n.width = 128; n.height = 128;
      var nc = n.getContext('2d');
      var id = nc.createImageData(128, 128);
      for (var i = 0; i < 128 * 128; i++) {
        var v = (Math.random() * 255) | 0;
        id.data[i * 4] = v; id.data[i * 4 + 1] = v; id.data[i * 4 + 2] = v;
        id.data[i * 4 + 3] = (Math.random() * 15) | 0;
      }
      nc.putImageData(id, 0, 0);
      noisePat = ctx.createPattern(n, 'repeat');
    }

    function makeDashSprite(w, len, alpha) {
      var pad = Math.ceil(w * 1.4);
      var cw = Math.ceil(w + pad * 2), ch = Math.max(2, Math.ceil(len));
      var c = document.createElement('canvas');
      c.width = cw * 2; c.height = ch * 2;
      var x = c.getContext('2d');
      x.scale(2, 2);
      var hg = x.createLinearGradient(0, 0, cw, 0);
      hg.addColorStop(0, 'rgba(232,240,252,0)');
      hg.addColorStop(0.24, 'rgba(232,240,252,' + (alpha * 0.34) + ')');
      hg.addColorStop(0.5, 'rgba(232,240,252,' + alpha + ')');
      hg.addColorStop(0.76, 'rgba(232,240,252,' + (alpha * 0.34) + ')');
      hg.addColorStop(1, 'rgba(232,240,252,0)');
      x.fillStyle = hg;
      x.fillRect(0, 0, cw, ch);
      var vg = x.createLinearGradient(0, 0, 0, ch);
      vg.addColorStop(0, 'rgba(0,0,0,0)');
      vg.addColorStop(0.22, 'rgba(0,0,0,1)');
      vg.addColorStop(0.78, 'rgba(0,0,0,1)');
      vg.addColorStop(1, 'rgba(0,0,0,0)');
      x.globalCompositeOperation = 'destination-in';
      x.fillStyle = vg;
      x.fillRect(0, 0, cw, ch);
      return { c: c, w: cw, h: ch };
    }

    function measure() {
      W = window.innerWidth || document.documentElement.clientWidth || 0;
      H = window.innerHeight || document.documentElement.clientHeight || 0;
      if (!W || !H || !cv) return;
      DPR = Math.min(window.devicePixelRatio || 1, 2);
      var pw = Math.max(1, Math.round(W * DPR));
      var ph = Math.max(1, Math.round(H * DPR));
      var sizeChanged = (cv.width !== pw || cv.height !== ph);
      if (sizeChanged) {
        cv.width = pw;
        cv.height = ph;
        cv.style.width = W + 'px';
        cv.style.height = H + 'px';
      }
      /* CSS 규격(left:50%, top:61%, height:46.5vh)으로 직접 계산해
         장면 전환 슬라이드·줌인·exiting/returning·이미지 미로드 시에도 좌표가 깨지지 않게 한다 */
      var aspect = (carEl && carEl.naturalWidth > 0 && carEl.naturalHeight > 0)
        ? (carEl.naturalWidth / carEl.naturalHeight) : (499 / 1100);
      var carH = H * 0.465;
      var carW = carH * aspect;
      var carCx = W / 2;
      var carCy = H * 0.61;
      var carTop = carCy - carH / 2;
      var carBottom = carCy + carH / 2;
      var carLeft = carCx - carW / 2;
      G = {
        cx: carCx,
        car: { x: carLeft, y: carTop, w: carW, h: carH, cx: carCx, cy: carCy, top: carTop, bottom: carBottom },
        laneL: carCx - carW * 0.68, laneR: carCx + carW * 0.68,
        outerL: W * 0.038, outerR: W * 0.962,
        blue: { l: carCx - carW * 0.42, r: carCx + carW * 0.42, top: -20, bottom: carTop + carH * 0.085 }
      };
      if (labelEl) labelEl.style.top = Math.round(H * 0.61 + 38) + 'px'; /* 원 바로 아래 */
      if (!noisePat) { try { makeNoise(); } catch (e) { noisePat = null; } }
      /* 정차 시 선명한 슬림 차선 ↔ 주행 시 같은 주기(period) 안에서 길어지는 모션블러 스트릭 */
      if (sizeChanged || !laneSprites.length) {
        var streakW = Math.max(10, Math.round(W * 0.032));
        var lanePeriod = Math.round(H * 0.30);
        var streakLen = Math.round(H * 0.28);
        var dashBase = Math.round(H * 0.12);
        laneSprites = [
          { sp: makeDashSprite(streakW, streakLen, 0.42), x: G.laneL, dash: dashBase, streak: streakLen, period: lanePeriod },
          { sp: makeDashSprite(streakW, streakLen, 0.42), x: G.laneR, dash: dashBase, streak: streakLen, period: lanePeriod }
        ];
      } else {
        laneSprites[0].x = G.laneL;
        laneSprites[1].x = G.laneR;
      }
      draw();
    }

    /* CSS transition과 같은 cubic-bezier 이징. 파란 경로·전조등 빛무리가
       차와 정확히 붙어 움직이게 한다 */
    function bezierEase(x, x1, y1, x2, y2) {
      if (x <= 0) return 0;
      if (x >= 1) return 1;
      var lo = 0, hi = 1, t = x, i, mt, cx;
      for (i = 0; i < 24; i++) {
        mt = 1 - t;
        cx = 3 * mt * mt * t * x1 + 3 * mt * t * t * x2 + t * t * t;
        if (cx < x) lo = t; else hi = t;
        t = (lo + hi) / 2;
      }
      mt = 1 - t;
      return 3 * mt * mt * t * y1 + 3 * mt * t * t * y2 + t * t * t;
    }
    function exitEase(x) { return bezierEase(x, 0.55, 0.06, 0.85, 0.36); }
    function returnEase(x) { return bezierEase(x, 0.22, 0.61, 0.36, 1); }

    /* 파란 경로 등장/퇴장 진행도 0~1 */
    function blueK(now) {
      if (anim.blue === 'on') return 1;
      if (anim.blue === 'hidden') return 0;
      var dur = anim.blue === 'appearing' ? 700 : 600;
      var k = Math.min(1, Math.max(0, (now - anim.blueT0) / dur));
      return anim.blue === 'appearing' ? k : 1 - k;
    }

    function draw() {
      if (!W || !H || !ctx || ctxLost || !G.car || !(G.car.w > 0) || !(G.car.h > 0)) return;
      if (!cv || !cv.isConnected) { scheduleRecover(); return; }
      try {
        drawFrame();
      } catch (e) {
        /* 컨텍스트가 깨져 그리기에 실패하면 캔버스를 새로 만들 때까지 그리기를 멈춘다 */
        ctxLost = true;
        scheduleRecover();
      }
    }

    function drawFrame() {
      ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
      ctx.clearRect(0, 0, W, H);

      /* 어두운 아스팔트 */
      var bg = ctx.createLinearGradient(0, 0, 0, H);
      bg.addColorStop(0, '#090c12');
      bg.addColorStop(0.45, '#0d1118');
      bg.addColorStop(1, '#070a10');
      ctx.fillStyle = bg;
      ctx.fillRect(0, 0, W, H);
      var side = ctx.createLinearGradient(0, 0, W, 0);
      side.addColorStop(0, 'rgba(0,0,0,.52)');
      side.addColorStop(0.22, 'rgba(0,0,0,0)');
      side.addColorStop(0.78, 'rgba(0,0,0,0)');
      side.addColorStop(1, 'rgba(0,0,0,.52)');
      ctx.fillStyle = side;
      ctx.fillRect(0, 0, W, H);

      /* 노이즈 텍스처 */
      if (noisePat) {
        ctx.save();
        ctx.globalAlpha = 0.5;
        ctx.fillStyle = noisePat;
        var oy = (anim.scroll * 0.35) % 128;
        ctx.translate(0, oy);
        ctx.fillRect(0, -128, W, H + 256);
        ctx.restore();
      }

      var boost = anim.boost;
      var b = G.blue;
      var nowMs = performance.now();
      /* 파란 경로는 처음엔 없고, 탭하면 차 앞에서 아래→위로 자라나며 나타난다.
         차가 빠져나갈 때는 차와 같이 위로 올라가 화면에서 사라진다 */
      /* 출발 예비 동작: 0~24%(0.26초) 동안 아래로 살짝 눌러앉았다가(dip = 차 높이 8%),
         24~100%(0.84초) 동안 그 자리에서 위로 폭발 가속해 화면 밖으로 나간다.
         두 구간 모두 경계(exitK=0.24)에서 속도가 0이라 꺾임 없이 C¹ 연속 */
      var exitK = anim.exitT0 ? Math.min(1, Math.max(0, (nowMs - anim.exitT0) / CAR_EXIT_MS)) : 0;
      var maxExit = H * 0.88; /* 차의 translateY(-88vh)와 동일 */
      var dip = G.car.h * 0.08; /* 예비 동작: 아래로 눌러앉는 깊이 */
      var exitOff;
      if (exitK < 0.24) {
        exitOff = -dip * Math.sin((exitK / 0.24) * Math.PI * 0.5); /* 아래로 (ease-out sine) */
      } else {
        var exU = (exitK - 0.24) / 0.76;
        exitOff = -dip + (maxExit + dip) * (exU * exU * exU); /* 위로 폭발 가속 (ease-in cubic) */
      }
      var bk = blueK(nowMs);
      var bkEase = 1 - Math.pow(1 - bk, 3);
      var blueBottom = b.bottom - exitOff;
      var blueTop = blueBottom - (blueBottom - (b.top - exitOff)) * bkEase;
      /* 복귀 중 차가 아래에서 올라올 때 전조등 빛무리도 같이 올라온다 */
      var returnOff = anim.returnT0
        ? (1 - returnEase(Math.min(1, Math.max(0, (nowMs - anim.returnT0) / 1400)))) * H * 0.88 : 0;

      /* 파란 FSD 경로: 패스포트 스타일 — 위로 갈수록 투명하게 페이드아웃, 네온/둥근 끝 제거 */
      if (bk > 0.003) {
      var bW = b.r - b.l;
      var bH = Math.max(1, blueBottom - blueTop);
      ctx.save();
      ctx.globalAlpha = Math.min(1, bk * 1.45);
      var bgGrad = ctx.createLinearGradient(0, blueTop, 0, blueBottom);
      bgGrad.addColorStop(0, 'rgba(10,126,255,0)');
      bgGrad.addColorStop(0.20, 'rgba(14,130,255,0.28)');
      bgGrad.addColorStop(0.55, 'rgba(16,132,255,0.80)');
      bgGrad.addColorStop(1, 'rgba(20,136,255,0.96)');
      ctx.fillStyle = bgGrad;
      ctx.fillRect(b.l, blueTop, bW, bH);
      /* 좌우 가장자리 아주 부드러운 페더링 */
      var sideFade = Math.max(4, bW * 0.06);
      var lf = ctx.createLinearGradient(b.l, 0, b.l + sideFade, 0);
      lf.addColorStop(0, 'rgba(9,12,18,0.85)');
      lf.addColorStop(1, 'rgba(9,12,18,0)');
      ctx.fillStyle = lf;
      ctx.fillRect(b.l, blueTop, sideFade, bH);
      var rf = ctx.createLinearGradient(b.r, 0, b.r - sideFade, 0);
      rf.addColorStop(0, 'rgba(9,12,18,0.85)');
      rf.addColorStop(1, 'rgba(9,12,18,0)');
      ctx.fillStyle = rf;
      ctx.fillRect(b.r - sideFade, blueTop, sideFade, bH);
      if (boost > 0.01) {
        ctx.save();
        ctx.beginPath();
        ctx.rect(b.l, blueTop, bW, bH);
        ctx.clip();
        var per = H * 0.42;
        for (var i = 0; i < 3; i++) {
          var yy = ((anim.sheen + i * per) % (blueBottom + per * 2)) - per * 1.5;
          var sg = ctx.createLinearGradient(0, yy, 0, yy + per * 0.5);
          sg.addColorStop(0, 'rgba(145,210,255,0)');
          sg.addColorStop(0.5, 'rgba(145,210,255,' + (0.18 * boost).toFixed(3) + ')');
          sg.addColorStop(1, 'rgba(145,210,255,0)');
          ctx.fillStyle = sg;
          ctx.fillRect(b.l, yy, bW, per * 0.5);
        }
        ctx.restore();
      }
      ctx.restore();
      }

      /* 바닥 접지 그림자(AO): 차체가 아스팔트에 묵직하게 붙어 보이도록 타이어·차체 밑에 바짝 깐다 */
      var car = G.car;
      var carYOff = -exitOff + returnOff;
      ctx.save();
      ctx.translate(car.cx, car.cy + carYOff + car.h * 0.01);
      ctx.scale(car.w * 0.58, car.h * 0.51);
      var aoGrad = ctx.createRadialGradient(0, 0, 0.25, 0, 0, 1);
      aoGrad.addColorStop(0, 'rgba(0,0,0,0.88)');
      aoGrad.addColorStop(0.68, 'rgba(0,0,0,0.58)');
      aoGrad.addColorStop(1, 'rgba(0,0,0,0)');
      ctx.fillStyle = aoGrad;
      ctx.beginPath();
      ctx.arc(0, 0, 1, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      /* 전조등 은은한 빛무리 */
      var ga = 0.28 + 0.34 * boost;
      for (var s = -1; s <= 1; s += 2) {
        var hx = car.cx + s * car.w * 0.44, hy = car.top + car.h * 0.085 - exitOff + returnOff;
        var rad = car.w * 0.80;
        var hg = ctx.createRadialGradient(hx, hy, 0, hx, hy, rad);
        hg.addColorStop(0, 'rgba(205,225,255,' + ga.toFixed(3) + ')');
        hg.addColorStop(0.35, 'rgba(170,200,255,' + (ga * 0.45).toFixed(3) + ')');
        hg.addColorStop(1, 'rgba(140,180,255,0)');
        ctx.fillStyle = hg;
        ctx.beginPath();
        ctx.arc(hx, hy, rad, 0, Math.PI * 2);
        ctx.fill();
      }

      /* 후미등 빨간 빛무리: 멈춰 있을 때만 브레이크등처럼 켜지고,
         달리기 시작하면(boost↑) 완전히 꺼진다. 멈출 때 다시 켜진다 */
      var ta = 0.62 * (1 - boost);
      for (var ts2 = -1; ts2 <= 1; ts2 += 2) {
        var tx = car.cx + ts2 * car.w * 0.40;
        var ty = car.bottom - car.h * 0.045 - exitOff + returnOff;
        var trad = car.w * 0.58;
        var tg = ctx.createRadialGradient(tx, ty, 0, tx, ty, trad);
        tg.addColorStop(0, 'rgba(255,45,45,' + ta.toFixed(3) + ')');
        tg.addColorStop(0.32, 'rgba(230,25,35,' + (ta * 0.55).toFixed(3) + ')');
        tg.addColorStop(1, 'rgba(200,10,25,0)');
        ctx.fillStyle = tg;
        ctx.beginPath();
        ctx.arc(tx, ty, trad, 0, Math.PI * 2);
        ctx.fill();
      }

      /* 좌우 차선: 정차·주행 모두 동일 주기(period=0.30H) 공유 → 출발 시 같은 선이 중심에서 위아래로 늘어나며 블러 */
      for (var li = 0; li < laneSprites.length; li++) {
        var ln = laneSprites[li];
        var period = ln.period;
        var off = ((anim.scroll % period) + period) % period;
        var sharpA = Math.max(0, 1 - boost);
        var blurA = Math.min(1, boost);
        var curLen = ln.dash + (ln.streak - ln.dash) * boost;
        var sw = Math.min(6, Math.max(4, Math.round(W * 0.011)));
        for (var yc = -period + off; yc < H + period; yc += period) {
          if (sharpA > 0.01) {
            ctx.save();
            ctx.globalAlpha = sharpA * 0.64;
            ctx.fillStyle = '#eef3fa';
            roundRectPath(ln.x - sw / 2, yc - curLen / 2, sw, curLen, 2);
            ctx.fill();
            ctx.restore();
          }
          if (blurA > 0.01) {
            ctx.save();
            ctx.globalAlpha = blurA;
            ctx.drawImage(ln.sp.c, ln.x - ln.sp.w / 2, yc - curLen / 2, ln.sp.w, curLen);
            ctx.restore();
          }
        }
      }
    }

    var ROAD_STOP_MS = 1400; /* 복귀·실패 시 점선이 서서히 멈추는 시간 */

    function tick(ts) {
      if (!anim.active) return;
      if (!anim.last) anim.last = ts;
      var dt = Math.min(0.05, Math.max(0, (ts - anim.last) / 1000));
      anim.last = ts;
      if (anim.stopT0) {
        /* 서서히 멈춤: 속도와 모션 블러가 함께 잦아들어 점선이 선명해지며 정지 */
        var sk = Math.min(1, Math.max(0, (ts - anim.stopT0) / ROAD_STOP_MS));
        anim.speed = anim.stopFromSpeed * (1 - sk) * (1 - sk);
        anim.boost = anim.stopFromBoost * (1 - sk);
        anim.scroll += anim.speed * dt;
        anim.sheen += anim.speed * 0.85 * dt;
        draw();
        if (sk >= 1) { finishStop(); return; }
        anim.raf = requestAnimationFrame(tick);
        return;
      }
      var elapsed = Math.max(0, (ts - anim.t0) / 1000);
      /* 차가 빠져나가는 동안 도로도 함께 훨씬 빠르게 가속(3.4 → 5.6화면/초) */
      var exitK = anim.exitT0 ? Math.min(1, Math.max(0, (ts - anim.exitT0) / 1100)) : 0;
      var target = H * (3.4 + 2.2 * exitK * exitK);
      var ramp = Math.min(1, elapsed / 1.8);
      var ease = ramp * ramp * (3 - 2 * ramp);    /* EV 가속: 부드러운 ease-in-out */
      anim.speed = target * ease;
      anim.boost = ease; /* 모션 블러도 속도와 함께 부드럽게 */
      anim.scroll += anim.speed * dt;
      anim.sheen += anim.speed * 0.85 * dt;
      draw();
      anim.raf = requestAnimationFrame(tick);
    }

    var restartTimer = 0;
    var driveAccelAt = 0; /* 도로 가속이 실제로 시작되는 시각(최소 주행 시간 기준) */

    /* 감속이 끝나고 파란선도 다 자란 뒤에야 도로 가속을 처음부터 시작한다 */
    function beginRoadAccel() {
      restartTimer = 0;
      anim.restartAt = 0;
      anim.stopT0 = 0;
      driveAccelAt = Date.now();
      anim.active = true;
      anim.last = 0;
      anim.t0 = performance.now();
      anim.speed = 0;
      anim.boost = 0;
      if (reduced()) { anim.boost = 0.5; draw(); return; }
      if (!anim.raf) anim.raf = requestAnimationFrame(tick);
    }

    function startDriving() {
      root.classList.remove('exiting');
      root.classList.remove('below');
      root.classList.remove('returning');
      root.classList.add('driving');
      anim.exitT0 = 0;
      anim.returnT0 = 0;
      /* 순서: 파란선이 먼저 아래에서 위로 자라나고(0.7초), 도로 가속은 그 이후에 시작된다 */
      var blueWait = 0;
      if (reduced()) { anim.blue = 'on'; }
      else {
        var bk0 = blueK(performance.now());
        anim.blue = 'appearing';
        anim.blueT0 = performance.now() - bk0 * 700; /* 거둬들이던 중이면 그 지점부터 다시 자란다 */
        blueWait = 700 * (1 - bk0);
      }
      if (anim.active && anim.stopT0) {
        /* 멈추는 도중 다시 탭(전송 실패 재시도): 순서를 지킨다.
           파란선이 다시 자라는 동안 도로는 마저 서서히 멈추고,
           파란선이 다 나타난 뒤에야 도로 가속이 처음부터 시작된다 */
        var stopEndAt = anim.stopT0 + ROAD_STOP_MS;
        var restartAt = Math.max(performance.now() + blueWait, stopEndAt);
        anim.restartAt = restartAt;
        driveAccelAt = Date.now() + (restartAt - performance.now());
        clearTimeout(restartTimer);
        restartTimer = setTimeout(beginRoadAccel, Math.max(0, restartAt - performance.now()));
        return;
      }
      if (anim.active) return;
      anim.active = true;
      anim.last = 0;
      anim.t0 = performance.now() + blueWait; /* 파란선이 다 자란 뒤부터 도로 가속 */
      driveAccelAt = Date.now() + blueWait;
      anim.speed = 0;
      anim.boost = 0;
      if (reduced()) { anim.boost = 0.5; draw(); return; }
      anim.raf = requestAnimationFrame(tick);
    }

    /* 도로를 서서히 멈춘다. 파란선도 함께 아래로 거둬들인다(복귀 때는 이미 없음) */
    function beginRoadStop() {
      if (anim.blue === 'on' || anim.blue === 'appearing') {
        var bk1 = blueK(performance.now());
        anim.blue = 'retracting';
        anim.blueT0 = performance.now() - (1 - bk1) * 600; /* 현재 길이에서 이어서 거둬들인다 */
      }
      if (!anim.active || reduced()) { finishStop(); return; }
      if (anim.stopT0) return;
      anim.stopT0 = performance.now();
      anim.stopFromSpeed = anim.speed;
      anim.stopFromBoost = anim.boost;
    }

    function finishStop() {
      anim.active = false;
      if (anim.raf) cancelAnimationFrame(anim.raf);
      anim.raf = 0; anim.last = 0;
      anim.speed = 0; anim.boost = 0; anim.stopT0 = 0;
      if (anim.blue === 'retracting') anim.blue = 'hidden';
      if (!returning && !anim.restartAt && !exiting) root.classList.remove('driving');
      draw();
    }

    var rzT = 0;
    var redrawT1 = 0;
    var redrawRaf1 = 0;
    var redrawRaf2 = 0;
    function scheduleRedraw() {
      if (redrawRaf1) cancelAnimationFrame(redrawRaf1);
      if (redrawRaf2) cancelAnimationFrame(redrawRaf2);
      clearTimeout(redrawT1);
      redrawRaf1 = requestAnimationFrame(function () {
        redrawRaf1 = 0;
        measure();
        redrawRaf2 = requestAnimationFrame(function () {
          redrawRaf2 = 0;
          draw();
        });
      });
      redrawT1 = setTimeout(function () { measure(); }, 160);
    }
    function onResize() {
      clearTimeout(rzT);
      rzT = setTimeout(measure, 120);
    }
    function wake() {
      if (!root || !root.isConnected) return;
      /* 화면이 다시 보일 때 캔버스가 깨져 있으면 새로 만들고, 아니면 다시 측정·그린다 */
      if (canvasBroken()) {
        if (recoverTimer) { clearTimeout(recoverTimer); recoverTimer = 0; }
        recreateCanvas();
        return;
      }
      scheduleRedraw();
    }
    function onVisible() {
      if (!document.hidden) wake();
    }



  /* ── 출발 완료·복귀 ── */
  var exiting = false;
  var returning = false;
  var returnTimer = 0;
  var driveStartedAt = 0;
  var exitTimer = 0;
  var finishTimer = 0;
  var MIN_DRIVE_MS = 1900;  /* 파란선 등장 0.7초 + 차가 달리는 모습 최소 1.2초 */
  var CAR_EXIT_MS = 1100;
  var ROAD_ONLY_MS = 900;
  var ROAD_RUN_LIMIT_MS = 10000; /* 차가 나간 뒤 도로만 달리는 최대 시간 */
  var roadStopTimer = 0;

  function depart() {
    driveStartedAt = Date.now();
    exiting = false;
    startDriving();
  }

  function finishDeparture() {
    return new Promise(function (resolve) {
      var wait = Math.max(0, MIN_DRIVE_MS - (Date.now() - driveStartedAt),
        driveAccelAt ? driveAccelAt + 1200 - Date.now() : 0);
      clearTimeout(exitTimer);
      exitTimer = setTimeout(function () {
        exiting = true;
        anim.exitT0 = performance.now();
        root.classList.add('exiting');
        var delay = reduced() ? 300 : CAR_EXIT_MS + ROAD_ONLY_MS;
        clearTimeout(finishTimer);
        finishTimer = setTimeout(function () {
          anim.blue = 'hidden';
          /* 도로만 10초까지 달리고 서서히 멈춘다. 탭하면 처음으로 돌아간다 */
          clearTimeout(roadStopTimer);
          roadStopTimer = setTimeout(function () {
            if (exiting && !returning) beginRoadStop();
          }, ROAD_RUN_LIMIT_MS);
          resolve();
        }, delay);
      }, wait);
    });
  }

  /* 전송 실패: 차는 제자리에서, 도로 점선과 파란선이 서서히 잦아들며 멈춘다 */
  function revert() {
    clearTimeout(roadStopTimer);
    clearTimeout(exitTimer);
    clearTimeout(finishTimer);
    clearTimeout(restartTimer);
    restartTimer = 0;
    anim.restartAt = 0;
    exiting = false;
    driveStartedAt = 0;
    root.classList.remove('exiting');
    anim.exitT0 = 0;
    beginRoadStop();
  }

  /* 차가 올라간 상태에서 탭: 점선이 서서히 멈추고, 차가 아래에서 올라와
     자기 자리에 위치한다. 파란선은 없다 */
  function reset() {
    clearTimeout(roadStopTimer);
    clearTimeout(exitTimer);
    clearTimeout(finishTimer);
    clearTimeout(restartTimer);
    restartTimer = 0;
    anim.restartAt = 0;
    exiting = false;
    driveStartedAt = 0;
    anim.blue = 'hidden';
    if (reduced()) {
      root.classList.remove('exiting');
      anim.exitT0 = 0;
      anim.returnT0 = 0;
      beginRoadStop();
      return Promise.resolve();
    }
    returning = true;
    root.classList.add('below');
    root.classList.remove('exiting');
    anim.exitT0 = 0;
    void carEl.offsetWidth; /* 순간 배치를 확정한 뒤 전환 시작 */
    root.classList.remove('below');
    root.classList.add('returning');
    anim.returnT0 = performance.now();
    beginRoadStop();
    return new Promise(function (resolve) {
      clearTimeout(returnTimer);
      returnTimer = setTimeout(function () {
        returning = false;
        root.classList.remove('returning');
        root.classList.remove('driving');
        anim.returnT0 = 0;
        draw();
        resolve();
      }, ROAD_STOP_MS + 60);
    });
  }

  return {
    mount: function (el) {
      root = el;
      var style = document.createElement('style');
      style.textContent = CSS;
      root.appendChild(style);
      var wrap = document.createElement('div');
      wrap.innerHTML = HTML;
      while (wrap.firstChild) root.appendChild(wrap.firstChild);
      initCanvas();
      if (carEl.complete && carEl.naturalWidth) measure();
      else carEl.addEventListener('load', measure);
      measure();
      scheduleRedraw();
      window.addEventListener('resize', onResize);
      window.addEventListener('orientationchange', onResize);
      window.addEventListener('pageshow', wake);
      document.addEventListener('visibilitychange', onVisible);
    },
    onShown: function () { measure(); scheduleRedraw(); },
    depart: depart,
    finishDeparture: finishDeparture,
    revert: revert,
    reset: reset,
    unmount: function () {
      clearTimeout(roadStopTimer);
      clearTimeout(exitTimer);
      clearTimeout(finishTimer);
      clearTimeout(returnTimer);
      clearTimeout(restartTimer);
      clearTimeout(rzT);
      clearTimeout(redrawT1);
      if (redrawRaf1) cancelAnimationFrame(redrawRaf1);
      if (redrawRaf2) cancelAnimationFrame(redrawRaf2);
      if (anim.raf) cancelAnimationFrame(anim.raf);
      anim.active = false;
      clearTimeout(recoverTimer); recoverTimer = 0;
      if (cv) {
        cv.removeEventListener('contextlost', onContextLost);
        cv.removeEventListener('contextrestored', onContextRestored);
      }
      window.removeEventListener('resize', onResize);
      window.removeEventListener('orientationchange', onResize);
      window.removeEventListener('pageshow', wake);
      document.removeEventListener('visibilitychange', onVisible);
      if (carEl) carEl.removeEventListener('load', measure);
    }
  };
}
