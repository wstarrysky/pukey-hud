// Read-only, dependency-free graph view. The evidence panel owns the selection.
(() => {
  'use strict';
  const TAU = 2 * Math.PI;
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const svg = (tag, attrs = {}) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k,v] of Object.entries(attrs)) el.setAttribute(k, v);
    return el;
  };
  const keyOf = (a, b) => JSON.stringify(a < b ? [a,b] : [b,a]);

  // "Weight" can mean degrees, odds, counts or currency in the evidence.
  // Only the number of incident relationships sets the visual node weight.
  function subset(data, focus, depth, filter) {
    const index = new Map(data.nodes.map(({id, group}) =>
      [id, {id, group, neighbors: new Set(), degree: 0, distance: Infinity}]));
    const links = data.links.filter(r => !filter || filter.includes(r.status));
    for (const {source:a,target:b} of links) {
      index.get(a).neighbors.add(b);
      index.get(b).neighbors.add(a);
    }
    const queue = [index.get(focus)];
    queue[0].distance = 0;
    for (const point of queue) {
      if (point.distance >= 2) continue;
      for (const id of point.neighbors) {
        const next = index.get(id);
        if (next.distance !== Infinity) continue;
        next.distance = point.distance + 1;
        queue.push(next);
      }
    }
    const nodes = [...index.values()].filter(p => depth === 'all' ?
      (!filter || p.neighbors.size || p.id === focus) : p.distance <= Number(depth));
    const seen = new Set(nodes), pairs = new Map();
    let count = 0;
    for (const {source,target} of links) {
      const a = index.get(source), b = index.get(target);
      if (!seen.has(a) || !seen.has(b)) continue;
      count++;
      a.degree++;
      b.degree++;
      pairs.set(keyOf(source,target), {a,b});
    }
    return {nodes, edges:[...pairs.values()], count};
  }

  // Fixed starting positions and a bounded cooling pass. No simulation runs
  // during pointer movement or while the page is idle.
  function layout(nodes, edges, full) {
    const n = nodes.length;
    const center = full ? null : nodes.find(p => p.distance === 0);
    const direct = nodes.filter(p => p.distance === 1);
    nodes.forEach((p, i) => {
      const first = !full && p.distance === 1;
      const angle = first ? TAU * direct.indexOf(p)/direct.length + .24 : i * 2.399963;
      const radius = p === center ? 0 : first ? 1 : Math.sqrt(i+1) * .68;
      p.x = Math.cos(angle) * radius;
      p.y = Math.sin(angle) * radius;
    });
    for (let pass=0; pass<155; pass++) {
      const step = .12 * (1 - pass/155);
      for (const p of nodes) {
        p.dx = -.065*p.x;
        p.dy = -.065*p.y;
      }
      for (let i=0; i<n; i++) {
        const a = nodes[i];
        for (let j=0; j<i; j++) {
          const b = nodes[j], dx = a.x-b.x, dy = a.y-b.y;
          const d2 = Math.max(.0001, dx*dx + dy*dy);
          const f = .44 / (d2 * (1 + .26*d2));
          a.dx += dx*f; a.dy += dy*f;
          b.dx -= dx*f; b.dy -= dy*f;
        }
      }
      for (const {a,b} of edges) {
        const dx = a.x-b.x, dy = a.y-b.y, d = Math.sqrt(dx*dx+dy*dy) || .01;
        const f = (d - 1.1) / d;
        a.dx -= dx*f; a.dy -= dy*f;
        b.dx += dx*f; b.dy += dy*f;
      }
      for (const p of nodes) {
        if (p === center) continue;
        const f = step / Math.max(1, Math.sqrt(p.dx*p.dx + p.dy*p.dy) / 3);
        p.x += p.dx * f;
        p.y += p.dy * f;
      }
    }
    // Scale to normalized coordinates so a resize does not restart the solver.
    for (const axis of ['x','y']) {
      const min = Math.min(...nodes.map(p => p[axis]));
      const max = Math.max(...nodes.map(p => p[axis]));
      const mid = full ? (max + min)/2 : (max + min)*.23;
      const span = Math.max(Math.abs(max-mid),Math.abs(mid-min),1.35);
      for (const p of nodes) p[axis] = (p[axis] - mid)/span;
    }
    for (const p of nodes) {p.baseX=p.x;p.baseY=p.y;}
  }

  // Different aspect ratios compress the shorter axis. Relax only near
  // collisions in viewport space, leaving the selected node stationary.
  function separate(nodes, selected, rx, ry) {
    for (const p of nodes) {p.x=p.baseX;p.y=p.baseY;}
    const gap = clamp(.60*Math.sqrt(4*rx*ry/nodes.length),13,64);
    for (let pass=0;pass<18;pass++) {
      for (let i=0;i<nodes.length;i++) {
        const a=nodes[i];
        for (let j=0;j<i;j++) {
          const b=nodes[j];
          const dx=(a.x-b.x)*rx, dy=(a.y-b.y)*ry;
          const d=Math.sqrt(dx*dx+dy*dy) || .01;
          const focus=a.id===selected || b.id===selected;
          const limit=Math.max(gap,a.radius+b.radius+(focus?22:5));
          if (d>=limit) continue;
          const amount=(limit-d)/d*(focus?1:.5);
          if (a.id!==selected) {
            a.x=clamp(a.x+dx*amount/rx,-1,1);
            a.y=clamp(a.y+dy*amount/ry,-1,1);
          }
          if (b.id!==selected) {
            b.x=clamp(b.x-dx*amount/rx,-1,1);
            b.y=clamp(b.y-dy*amount/ry,-1,1);
          }
        }
      }
    }
  }

  window.PukeyNetwork = function(host, data, {onSelect, compact=false}={}) {
    const controller = new AbortController();
    const listen = (on, name, fn, opts={}) =>
      on.addEventListener(name, fn, {...opts, signal:controller.signal});
    const controls = document.createElement('div');
    controls.className = 'pk-controls';
    controls.innerHTML = `
      <div role="group" aria-label="关系范围">
        <button type="button" data-depth="1" title="直接关联">1 跳</button>
        <button type="button" data-depth="2" title="直接与间接关联">2 跳</button>
        <button type="button" data-depth="all">全图</button>
      </div>
      <div role="group" aria-label="图谱视图">
        <button type="button" data-cmd="out" aria-label="缩小" title="缩小">−</button>
        <button type="button" data-cmd="in" aria-label="放大" title="放大">+</button>
        <button type="button" data-cmd="reset" aria-label="复位" title="复位布局与缩放">
          <svg viewBox="0 0 24 24"><path d="M4 10a8 8 0 1 1 1 6M4 4v6h6"/></svg>
        </button>
        <button type="button" data-cmd="expand" aria-label="展开图谱" title="展开图谱">
          <svg viewBox="0 0 24 24"><path d="M3 9V3H9M15 3h6v6M21 15v6h-6M9 21H3v-6"/></svg>
        </button>
      </div>`;
    const stage = svg('svg', {class:'pk-stage', role:'group', 'aria-label':'关系网络，方向键选择节点，回车查看关联，滚轮缩放，拖动画布平移'});
    const stats = document.createElement('small');
    stats.className = 'pk-stats';
    stats.setAttribute('aria-live', 'polite');
    host.classList.add('pk-net');
    host.classList.toggle('pk-compact', compact);
    host.replaceChildren(controls,stage,stats);
    const expand = controls.querySelector('[data-cmd="expand"]');
    // At phone widths the second ring crowds out the direct neighbors' names.
    let depth = compact || matchMedia('(max-width: 600px)').matches ? '1' : '2';
    let selection, evidence, nodes=[], edges=[], hover, drag;
    let zoom=1, panX=0, panY=0, width=0, height=0, rx=1, ry=1, pending=0;
    const position = e => {
      const r = stage.getBoundingClientRect();
      return {x:e.clientX-r.left, y:e.clientY-r.top};
    };
    const target = e => nodes.find(p => p.id === e.target.closest('.pk-node')?.dataset.id);

    function paint() {
      pending=0;
      if (!width || !height) return;
      const priority = p => p===hover ? 1000 : p.id===selection ? 900 :
        (hover?.neighbors.has(p.id)?300:0) + (p.distance===1?100:0) + p.degree;
      const ordered = [...nodes].sort((a,b) => priority(b)-priority(a));
      const labels=[];
      for (const p of nodes) {
        p.cx = width/2 + panX + p.x*rx*zoom;
        p.cy = height/2 + panY + p.y*ry*zoom;
        p.el.setAttribute('transform', 'translate('+p.cx+' '+p.cy+')');
        p.el.classList.toggle('pk-muted', !!hover && p!==hover && !hover.neighbors.has(p.id));
        p.el.classList.toggle('pk-hot', p===hover);
      }
      for (const {a,b,el} of edges) {
        el.setAttribute('d','M'+a.cx+' '+a.cy+'L'+b.cx+' '+b.cy);
        el.classList.toggle('pk-lit',hover ? a===hover||b===hover : a.id===selection||b.id===selection);
        el.classList.toggle('pk-muted',!!hover && a!==hover && b!==hover);
      }
      // Text stays at reading size as the user zooms. Prioritize the active
      // point and reveal crowded labels on hover, keyboard focus or zoom.
      for (const p of ordered) {
        const half=p.textWidth/2 + 3;
        const cx=clamp(p.cx,half,width-half), y=p.cy+p.radius+4;
        const box={l:cx-half,r:cx+half,t:y-1,b:y+17};
        const visible=p.cx>=0 && p.cx<=width && p.cy>=0 && p.cy<=height &&
          box.b<=height && !labels.some(b => b.l<box.r && b.r>box.l && b.b>box.t && b.t<box.b) &&
          (p===hover || p.id===selection || !nodes.some(b =>
            b!==p && b.cx+b.radius>box.l && b.cx-b.radius<box.r && b.cy+b.radius>box.t && b.cy-b.radius<box.b));
        p.label.setAttribute('visibility',visible?'visible':'hidden');
        if (visible) {
          p.label.setAttribute('x',cx-p.cx);
          labels.push(box);
        }
      }
    }
    function schedule() {
      if (!pending) pending=requestAnimationFrame(paint);
    }
    function resize() {
      width=stage.clientWidth;
      height=stage.clientHeight;
      rx=Math.max(1,width/2-Math.min(68,width*.13));
      ry=Math.max(1,height/2-32);
      if (width && height && nodes.length) separate(nodes,selection,rx,ry);
      schedule();
    }
    function build() {
      const graph = subset(data,selection,depth,evidence);
      nodes=graph.nodes; edges=graph.edges;
      layout(nodes,edges,depth==='all');
      hover=drag=null;
      stage.replaceChildren();
      for (const edge of edges) {
        edge.el=svg('path',{class:'pk-edge'});
        stage.append(edge.el);
      }
      for (const p of nodes) {
        const current = p.id===selection;
        const weight=Math.min(8,1+Math.sqrt(p.degree)*1.6);
        p.radius = current ? 12 : 2 + weight*(depth==='all' ? .74 : p.distance===1 ? 1 : .84);
        const g=svg('g',{class:'pk-node', 'data-id':p.id, role:'button', tabindex:current?0:-1,
          'aria-label':p.id+'，'+p.group+'，'+p.degree+' 条关系','aria-pressed':String(current)});
        p.el=g;
        g.append(svg('circle',{class:'pk-hit', r:Math.max(11,p.radius+3)}),
                 svg('circle',{class:'pk-dot',r:p.radius}));
        p.label=svg('text', {y:p.radius+17,'text-anchor':'middle'});
        p.label.textContent=p.id;
        g.append(p.label);
        stage.append(g);
      }
      for (const p of nodes) p.textWidth=p.label.getComputedTextLength();
      for (const btn of controls.querySelectorAll('[data-depth]'))
        btn.setAttribute('aria-pressed',String(btn.dataset.depth===depth));
      host.dataset.nodes=nodes.length;
      host.dataset.relations=graph.count;
      stats.textContent=nodes.length+' 个节点　'+graph.count+' 条关系';
      resize();
    }
    function reset() {
      zoom=1; panX=panY=0;
      if (selection) build();
    }
    function show(id, filter) {
      if (!data.nodes.some(p=>p.id===id)) return;
      const keep = depth==='all' && String(filter)===String(evidence);
      selection=id; evidence=filter;
      if (!keep) reset();
      else build();
    }
    function scale(factor, x=width/2, y=height/2) {
      const next=clamp(zoom*factor,.35,7);
      panX=(x-width/2)*(1-next/zoom)+panX*next/zoom;
      panY=(y-height/2)*(1-next/zoom)+panY*next/zoom;
      zoom=next;
      schedule();
    }
    function expandMap() {
      const open=host.classList.toggle('pk-expanded');
      expand.title=open?'收起图谱':'展开图谱';
      expand.setAttribute('aria-label',expand.title);
      expand.setAttribute('aria-pressed',String(open));
    }
    function choose(p) {
      if (p && p.id!==selection) onSelect?.(p.id);
    }
    listen(controls,'click',e=>{
      const btn=e.target.closest('button');
      if (!btn) return;
      if (btn.dataset.depth) {depth=btn.dataset.depth; reset();}
      switch(btn.dataset.cmd) {
        case 'in':scale(1.3);break;
        case 'out':scale(1/1.3);break;
        case 'reset':reset();break;
        case 'expand':expandMap();break;
      }
    });
    listen(stage,'wheel',e=>{
      e.preventDefault();
      const p=position(e);
      scale(Math.exp(clamp(-e.deltaY*(e.deltaMode? .04 : .0018),-.6,.6)),p.x,p.y);
    },{passive:false});
    listen(stage,'pointerdown',e=>{
      if (e.button!==0 || drag) return;
      stage.setPointerCapture(e.pointerId);
      const p=target(e);
      drag={...position(e),id:e.pointerId,p,x0:p?p.x:panX,y0:p?p.y:panY};
    });
    listen(stage,'pointermove',e=>{
      if (!drag) {
        const p=target(e);
        if (hover!==p) {hover=p;schedule();}
        return;
      }
      if (drag.id!==e.pointerId) return;
      const {x,y}=position(e), dx=x-drag.x, dy=y-drag.y;
      if (!drag.moved && Math.hypot(dx,dy)<4) return;
      drag.moved=true;
      stage.classList.add('pk-drag');
      if (drag.p) {
        drag.p.x=drag.x0+dx/(rx*zoom);
        drag.p.y=drag.y0+dy/(ry*zoom);
      } else {panX=drag.x0+dx; panY=drag.y0+dy;}
      schedule();
    });
    listen(stage,'pointerup',e=>{
      if (drag?.id===e.pointerId && !drag.moved) choose(drag.p);
    });
    listen(stage,'click',e=>{if (!e.detail) choose(target(e));});
    listen(stage,'lostpointercapture',()=>{drag=null;stage.classList.remove('pk-drag');});
    listen(stage,'pointerleave',()=>{hover=null;schedule();});
    listen(stage,'focusin',e=>{hover=target(e);schedule();});
    listen(stage,'focusout',()=>{hover=null;schedule();});
    listen(host,'keydown',e=>{
      if (e.key==='Escape' && host.classList.contains('pk-expanded')) {
        e.preventDefault();expandMap();return;
      }
      const p=target(e);
      if (!p) return;
      if (['Enter',' '].includes(e.key)) {
        e.preventDefault();choose(p);nodes.find(n=>n.id===selection)?.el.focus({preventScroll:true});
      } else if (e.key==='0') reset();
      else if (e.key==='+' || e.key==='=') scale(1.3);
      else if (e.key==='-') scale(1/1.3);
      else if (e.key.startsWith('Arrow')) {
        e.preventDefault();
        const axis=['ArrowUp','ArrowDown'].includes(e.key)?'cy':'cx';
        const sign=['ArrowUp','ArrowLeft'].includes(e.key)?-1:1;
        const cost=n=>Math.hypot(n.cx-p.cx,n.cy-p.cy)**2 / (sign*(n[axis]-p[axis]));
        const next=nodes.filter(n=>sign*(n[axis]-p[axis])>0).sort((a,b)=>cost(a)-cost(b))[0];
        if (next) next.el.focus({preventScroll:true});
      }
    });
    const observer=new ResizeObserver(resize);
    observer.observe(stage);
    return {show,reset,destroy(){
      controller.abort();observer.disconnect();cancelAnimationFrame(pending);
      host.replaceChildren();host.classList.remove('pk-net','pk-compact','pk-expanded');
    }};
  };
})();
