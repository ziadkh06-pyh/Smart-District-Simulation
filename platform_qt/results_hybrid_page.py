"""Hybrid UI pilot: HTML Results Dashboard inside the Qt shell (Phase 2).

Presentation lives in HTML/CSS/JS rendered by ONE local QWebEngineView;
all data preparation stays in Python and reuses the accepted shared
view-model (``run_results.build_run_view`` + the native page's prepared
helpers). The page receives one JSON payload per record through a
QWebChannel bridge (signals/slots only: run selection, level filter,
export requests). No KPI calculation happens in JavaScript — bins,
hero values, stop rows, findings, and series points are all prepared
in Python; JS only lays them out.

Safety: if Qt WebEngine is unavailable or the HTML fails to load, the
page falls back to the existing native ``ResultsPage`` widget (full
behavior preserved) with a visible notice. No network access is used:
the HTML is fully inline.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QLabel, QPushButton, QVBoxLayout, QWidget

from . import theme
from ._bundle import load_viewer_module
from .results_page import (
    ResultsPage,
    _run_results,
    _run_store,
    build_run_view,
    concise_findings,
    format_minutes,
    journey_breakdown_segments,
    journey_histogram_bins,
    passenger_hero_values,
    prepare_stop_rows,
    waiting_histogram_bins,
)

try:  # WebEngine is optional at runtime: absence must never crash the shell
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebChannel import QWebChannel

    _WEBENGINE_IMPORT_ERROR: Exception | None = None
except Exception as exc:  # pragma: no cover - exercised on machines w/o WebEngine
    QWebEngineView = None  # type: ignore[assignment]
    QWebChannel = None  # type: ignore[assignment]
    _WEBENGINE_IMPORT_ERROR = exc

# Simulation clock origin/span derived from the shared Stage-1 helper
# (virtual_clock_hours: sim 0 -> 06:00, sim end -> 22:00), never hardcoded here.
_viewer_clock = load_viewer_module("sumo_viewer_clock")
_CLOCK_START_S = _viewer_clock.virtual_clock_hours(0.0, 7200.0) * 3600.0
_CLOCK_SPAN_S = (_viewer_clock.virtual_clock_hours(7200.0, 7200.0) - _viewer_clock.virtual_clock_hours(0.0, 7200.0)) * 3600.0

_HIDDEN_GROUPS = ("Traffic", "Safety", "Passenger Peaks", "Technical Overheads", "Passenger Accounting")
_STATUS_TEXT = {
    "valid_completed": "Completed",
    "partial_stopped": "Stopped — Partial",
    "failed": "Failed",
    "running": "In Progress",
    "artifact_excluded": "Excluded Artefact",
}

_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Run Results</title>
<style>
  :root{--ivory:#ECE9E1;--paper:#F3F0E8;--navy:#173B63;--blue:#3478B8;--blue-soft:#7AA7CC;
        --light:#DCE8F2;--ink:#20303F;--muted:#5F6E7E;--border:#D3D9E0;--card:#FCFBF7;}
  *{box-sizing:border-box}
  body{margin:0;background:var(--ivory);color:var(--ink);font-family:"Segoe UI",sans-serif;font-size:13px;line-height:1.45;}
  header{position:sticky;top:0;background:var(--navy);padding:18px 24px;display:flex;align-items:center;gap:16px;z-index:5;border-bottom:3px solid var(--blue);}
  header h1{font-family:Georgia,"Times New Roman",serif;font-size:22px;margin:0;font-weight:700;letter-spacing:.01em;color:#FFFFFF;}
  header .sub{color:var(--light);font-size:12px;margin-top:2px;}
  .pill{background:rgba(255,255,255,.08);border:1px solid var(--light);border-radius:999px;padding:4px 14px;font-size:12px;font-weight:700;color:var(--light);}
  .pill.partial{border-color:var(--light);color:#FFFFFF;background:var(--blue);}
  .pill.failed{border-color:#B42318;color:#B42318;background:#FDECEA;}
  .pill.error{border-color:#B42318;color:#B42318;background:#FDECEA;}
  main{padding:20px 24px 32px;max-width:1220px;margin:0 auto;}
  .toolbar{display:flex;gap:10px;align-items:center;margin-bottom:6px;flex-wrap:wrap;}
  button{background:#FFFFFF;color:var(--navy);border:1px solid #B9C6D4;border-radius:8px;padding:8px 16px;font-weight:600;cursor:pointer;font-family:inherit;}
  button:hover{border-color:var(--blue);background:var(--light);}
  button.primary{background:var(--blue);border-color:var(--navy);color:#FFFFFF;}
  button.primary:hover{background:var(--navy);}
  button.active{background:var(--navy);border-color:var(--navy);color:#FFFFFF;}
  select{background:#FFFFFF;color:var(--ink);border:1px solid #B9C6D4;border-radius:8px;padding:7px 10px;font-family:inherit;}
  #runs{display:none;background:var(--card);border:1px solid var(--border);border-radius:10px;padding:10px;margin-bottom:14px;}
  #runs.open{display:block;}
  #runs button{display:block;width:100%;text-align:left;margin:4px 0;background:transparent;border-color:transparent;font-weight:400;color:var(--ink);}
  #runs button:hover{background:var(--light);}
  #runs button.selected{background:var(--navy);color:#FFFFFF;font-weight:700;}
  .hero{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:16px 0 6px;}
  .card{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:18px;box-shadow:0 1px 3px rgba(23,59,99,.06);}
  .kpi .label{font-size:10px;letter-spacing:.09em;font-weight:700;text-transform:uppercase;}
  .kpi .value{font-size:32px;font-weight:750;margin:8px 0 3px;color:var(--navy);letter-spacing:-.01em;}
  .kpi .sub{color:var(--muted);font-size:12.5px;}
  h2{font-family:Georgia,"Times New Roman",serif;font-size:17px;margin:26px 0 8px;color:var(--navy);border-bottom:1px solid var(--border);padding-bottom:6px;}
  .muted{color:var(--muted);font-size:12px;}
  .notice{background:#EAF1F8;border:1px solid var(--blue);border-left:4px solid var(--navy);color:var(--navy);border-radius:8px;padding:12px 16px;margin:12px 0;}
  .partial-banner{display:flex;gap:12px;align-items:flex-start;background:#EAF1F8;border:1px solid #B9D2E8;border-left:4px solid #3478B8;border-radius:8px;padding:12px 16px;margin:14px 0 4px;color:#173B63;font-size:13.5px;font-weight:600;line-height:1.45;}
  .partial-banner .info-icon{flex:none;width:22px;height:22px;border-radius:50%;background:#3478B8;color:#FFFFFF;display:flex;align-items:center;justify-content:center;font-weight:800;font-size:13px;margin-top:1px;}
  .stacked{display:flex;height:40px;border-radius:8px;overflow:hidden;margin:8px 0;border:1px solid var(--border);}
  .stacked div{display:flex;align-items:center;justify-content:center;font-weight:700;font-size:13px;color:#FFFFFF;}
  .legend{display:flex;gap:18px;flex-wrap:wrap;font-size:12px;color:var(--ink);margin:6px 0 2px;}
  .sw{display:inline-block;width:12px;height:12px;border-radius:3px;margin-right:6px;vertical-align:-2px;}
  .hbar-row{display:flex;align-items:center;gap:10px;margin:6px 0;}
  .hbar-label{width:170px;text-align:right;font-weight:600;flex:none;color:var(--ink);}
  .hbar-track{flex:1;height:18px;background:#E8EEF4;border-radius:4px;position:relative;}
  .hbar-fill{height:100%;border-radius:4px;}
  .hbar-val{width:190px;flex:none;font-weight:700;color:var(--navy);}
  .hist{display:flex;align-items:flex-end;gap:10px;height:190px;border-bottom:2px solid #B9C6D4;padding:24px 8px 0;background:var(--card);border:1px solid var(--border);border-bottom:none;border-radius:10px 10px 0 0;}
  .hist-col{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;}
  .hist-bar{width:68%;border-radius:4px 4px 0 0;}
  .hist-top{font-size:11px;font-weight:700;margin-bottom:4px;color:var(--navy);}
  .hist-labels{display:flex;gap:10px;padding:6px 8px 8px;background:var(--card);border:1px solid var(--border);border-top:none;border-radius:0 0 10px 10px;}
  .hist-labels span{flex:1;text-align:center;font-size:12px;color:var(--muted);}
  .axis{font-size:12px;color:var(--muted);text-align:center;margin-top:4px;}
  table{width:100%;border-collapse:collapse;}
  td,th{padding:8px 10px;border-bottom:1px solid var(--border);text-align:left;}
  td.v{text-align:right;font-weight:700;color:var(--navy);}
  /* technical details hidden in hybrid view (Phase 2.3) */
  summary{cursor:pointer;font-weight:700;color:var(--navy);padding:6px 0;}
  .finding{margin:6px 0;} .finding .dot{color:var(--blue);}
  .empty{padding:28px;text-align:center;color:var(--muted);}
  svg{width:100%;height:180px;background:var(--card);border:1px solid var(--border);border-radius:10px;}
  svg.series-svg{height:auto;display:block;background:transparent;border:none;border-radius:0;}
  .chart-card{background:#F7F5EF;border:1px solid var(--border);border-radius:10px;padding:8px 12px 2px;margin-top:4px;}
  .mini-title{font-size:13px;color:var(--navy);margin:14px 0 4px;}
  .mini-title:first-of-type{margin-top:6px;}
  .stats{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:10px 0;}
  .stat{background:var(--card);border:1px solid var(--border);border-radius:10px;padding:14px 16px;}
  .stat .label{font-size:11px;letter-spacing:.06em;letter-spacing:.08em;color:var(--muted);font-weight:700;text-transform:uppercase;}
  .stat .value{font-size:22px;font-weight:750;color:var(--navy);margin:5px 0 2px;}
  .stat .sub{color:var(--muted);font-size:12px;}
  .relbar{height:26px;border-radius:7px;background:#E3E8EE;overflow:hidden;border:1px solid var(--border);display:flex;margin:8px 0;}
  .relbar .done{background:var(--blue);height:100%;transition:width .6s ease;}
  .series-legend{display:flex;gap:14px;margin:6px 0 2px;font-size:12px;}
  .series-legend button{padding:3px 10px;font-size:12px;border-radius:999px;}
  .series-legend button.off{opacity:.45;text-decoration:line-through;}
  @keyframes fadeUp{from{opacity:0;transform:translateY(6px);}to{opacity:1;transform:none;}}
  .card,.stat,h2,.hbar-row,details{animation:fadeUp .45s ease both;}
  .hbar-fill{animation:barGrow .6s ease both;transform-origin:left;}
  @keyframes barGrow{from{transform:scaleX(0);}to{transform:scaleX(1);}}
  .hist-bar{transition:height .5s ease;}
  .card.kpi,.stat{transition:transform .18s ease,border-color .18s ease,box-shadow .18s ease;}
  .card.kpi:hover,.stat:hover{transform:translateY(-2px);border-color:var(--blue);box-shadow:0 4px 14px rgba(23,59,99,.10);}
  .hbar-row{border-radius:6px;padding:2px 6px;transition:background .15s ease,opacity .2s ease;}
  .hbar-row:hover{background:#EEF2F7;}
  .hbar-row.dim{opacity:.45;}
  .stop-row{cursor:pointer;}
  .stop-row:hover .hbar-fill{filter:brightness(1.15);}
  #stop-detail{background:#EAF1F8;border:1px solid var(--blue);border-left:4px solid var(--navy);border-radius:8px;padding:10px 14px;margin:8px 0;color:var(--navy);}
  #chart-tooltip{position:fixed;pointer-events:none;background:var(--navy);color:#FFFFFF;border-radius:8px;padding:8px 12px;font-size:12px;font-weight:600;opacity:0;transition:opacity .15s ease;z-index:50;box-shadow:0 4px 14px rgba(23,59,99,.25);}
  polyline{transition:opacity .3s ease;}
  #content{animation:fadeUp .3s ease both;}
  @media (prefers-reduced-motion: reduce){*{animation:none !important;transition:none !important;}}
  .stats{grid-template-columns:repeat(4,1fr);}
  @media(max-width:900px){.hero,.stats{grid-template-columns:repeat(2,1fr);}.hbar-label{width:120px;}.hbar-val{width:140px;}}
</style></head>
<body>
<header><div><h1>Run Results</h1><div class="sub">Post-run results from persisted run records. Live values never appear here.</div></div>
<div style="margin-left:auto" id="status-pill" class="pill">—</div></header>
<main>
  <div class="toolbar">
    <button id="browse-btn">Browse Saved Runs</button>
    <span id="level-filter-wrap" style="display:none;gap:8px;align-items:center;">Simulation
      <select id="level-filter"></select></span>
    <span style="flex:1"></span>
  </div>
  <div id="runs"></div>
  <div id="content"><div class="empty">Loading results…</div></div>
</main>
<script>
let bridge=null, payload=null, expanded=false;
function esc(s){return String(s==null?"":s).replace(/[&<>"']/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c];});}
function pct(v,max){return max>0?Math.max(0,100*v/max):0;}
function gridCols(n){if(n<=3)return Math.max(1,n);if(n===4)return 4;if(n<=6)return 3;return 4;}
function renderBars(rows,max,colorFn,valFn){
  return rows.map(function(r){var v=valFn(r);return '<div class="hbar-row"><div class="hbar-label">'+esc(r.label)+'</div>'+
  '<div class="hbar-track"><div class="hbar-fill" title="'+esc(r.label)+': '+esc(r.display)+'" style="width:'+pct(v,max)+'%;background:'+colorFn(r)+'"></div></div>'+
  '<div class="hbar-val">'+esc(r.display)+'</div></div>';}).join("");
}
var hiddenSeries={};
function niceAxis(maxV){
  // Nice steps 1/2/2.5/5/10 x 10^k, exactly 4 intervals so both axes align.
  if(!(maxV>0)) return {step:1, axisMax:4, ticks:[0,1,2,3,4]};
  var raw=maxV/4, mag=Math.pow(10,Math.floor(Math.log10(raw))), norm=raw/mag;
  var steps=[1,2,2.5,5,10], ns=10;
  for(var i=0;i<steps.length;i++){if(steps[i]>=norm){ns=steps[i];break;}}
  var step=ns*mag;
  return {step:step, axisMax:step*4, ticks:[0,step,step*2,step*3,step*4]};
}
function smoothPassenger(points){
  // Centered moving average; window scales with data size; endpoints preserved.
  var n=points.length;
  if(n<5) return points.slice();
  var win=Math.max(3,Math.min(21,Math.floor(n/40)*2+1));
  if(win%2===0) win+=1;
  var half=Math.floor(win/2), out=[];
  for(var i=0;i<n;i++){
    if(i===0||i===n-1){out.push(points[i]);continue;}
    var a=Math.max(0,i-half), b=Math.min(n-1,i+half), sum=0;
    for(var j=a;j<=b;j++) sum+=points[j][1];
    out.push([points[i][0], sum/(b-a+1)]);
  }
  return out;
}
function niceAxisInt(maxV){
  // Integer-only nice steps (1/2/5/10 x 10^k), at most ~4-5 intervals, with headroom.
  if(!(maxV>0)) return {step:1, axisMax:4, ticks:[0,1,2,3,4]};
  var raw=maxV/4, mag=Math.pow(10,Math.floor(Math.log10(raw))), steps=[1,2,5,10], ns=10;
  for(var i=0;i<steps.length;i++){if(steps[i]>=raw/mag){ns=steps[i];break;}}
  var step=Math.max(1,ns*mag);
  var n=Math.max(4,Math.ceil(maxV/step));
  if(n*step<=maxV) n+=1;  // headroom: peak never stuck at the top edge
  var ticks=[]; for(var k=0;k<=n;k++) ticks.push(k*step);
  return {step:step, axisMax:step*n, ticks:ticks};
}
function smoothPassenger(points){
  var n=points.length;
  if(n<5) return points.slice();
  var win=Math.max(3,Math.min(21,Math.floor(n/40)*2+1));
  if(win%2===0) win+=1;
  var half=Math.floor(win/2), out=[];
  for(var i=0;i<n;i++){
    if(i===0||i===n-1){out.push(points[i]);continue;}
    var a=Math.max(0,i-half), b=Math.min(n-1,i+half), sum=0;
    for(var j=a;j<=b;j++) sum+=points[j][1];
    out.push([points[i][0], sum/(b-a+1)]);
  }
  return out;
}
function renderSeries(series,title,clock){
  series=(series||[]).filter(function(s){return s.label!=="Vehicles in network";});
  if(!series.length) return "";
  var cmap={"Waiting":"#4A90D9","Onboard":"#173B63","Waiting passengers":"#4A90D9","Onboard passengers":"#173B63"};
  var allPts=[]; series.forEach(function(s){s.points.forEach(function(p){allPts.push(p[0]);});});
  if(!allPts.length) return "";
  var minX=Math.min.apply(null,allPts), maxX=Math.max.apply(null,allPts);
  var maxP=0; series.forEach(function(s){s.points.forEach(function(p){maxP=Math.max(maxP,p[1]);});});
  var ax=niceAxisInt(maxP);
  var startS=(clock&&typeof clock.start_s==="number")?clock.start_s:0;
  var spanS=(clock&&typeof clock.span_s==="number")?clock.span_s:57600;
  var endS=(clock&&typeof clock.end_s==="number"&&clock.end_s>0)?clock.end_s:7200;
  function clockS(t){return startS+(endS>0?(t/endS)*spanS:t);}
  function fmtClock(cs){cs=Math.round(cs);var hh=Math.floor(cs/3600)%24,mm=Math.floor((cs%3600)/60);return (hh<10?"0":"")+hh+":"+(mm<10?"0":"")+mm;}
  function fmtSim(t){return fmtClock(clockS(t));}
  // Nice clock-time steps targeting about 5-7 labels over the visible duration.
  var clockDur=Math.abs(clockS(maxX)-clockS(minX));
  var xc=[60,300,600,900,1800,3600,7200], xstep=xc[xc.length-1];
  for(var ci=0;ci<xc.length;ci++){if(xc[ci]>=clockDur/6){xstep=xc[ci];break;}}
  var xTicks=[]; var firstClock=Math.ceil(clockS(minX)/xstep)*xstep;
  for(var cv=firstClock;cv<=clockS(maxX)+1e-9;cv+=xstep) xTicks.push(cv);
  if(xTicks.length<2) xTicks=[clockS(minX),clockS(maxX)];
  var W=640,H=184,L=46,R=14,T=18,B=28;
  function X(t){return L+(maxX>minX?(t-minX)/(maxX-minX)*(W-L-R):0);}
  function Y(v){return T+(H-T-B)*(1-v/ax.axisMax);}
  function smoothed(s){return smoothPassenger(s.points);}
  function pts(s){return smoothed(s).map(function(p){return X(p[0]).toFixed(1)+","+Y(p[1]).toFixed(1);}).join(" ");}
  var anyHidden=series.some(function(s){return hiddenSeries[s.label];});
  var out='<h2>'+esc(title)+'</h2><div class="chart-card"><div class="series-legend">'+series.map(function(s,i){return '<button data-series="'+i+'" class="'+(hiddenSeries[s.label]?"off":"")+'"><span class="sw" style="background:'+(cmap[s.label]||s.color)+'"></span>'+esc(s.label)+'</button>';}).join("");
  if(anyHidden) out+='<button id="show-all-series" title="Show all series">Show all</button>';
  out+='</div><div style="position:relative"><div id="chart-tooltip"></div><svg class="series-svg" viewBox="0 0 '+W+' '+H+'" preserveAspectRatio="none" role="img" aria-label="'+esc(title)+'">';
  ax.ticks.forEach(function(tk){
    var yy=Y(tk);
    out+='<line x1="'+L+'" y1="'+yy.toFixed(1)+'" x2="'+(W-R)+'" y2="'+yy.toFixed(1)+'" stroke="#E1E7EE" stroke-width="1"/>';
    out+='<text x="'+(L-7)+'" y="'+(yy+4).toFixed(1)+'" text-anchor="end" font-size="11" fill="#7A8CA3">'+Math.round(tk)+'</text>';});
  xTicks.forEach(function(cv){
    var tv=(cv-startS)/spanS*endS;
    out+='<text x="'+X(tv).toFixed(1)+'" y="'+(H-8)+'" text-anchor="middle" font-size="11" fill="#5F6E7E">'+fmtClock(cv)+'</text>';});
  out+='<line x1="'+L+'" y1="'+(H-B)+'" x2="'+(W-R)+'" y2="'+(H-B)+'" stroke="#C7D2DE" stroke-width="1"/>';
  var midY=(T+H-B)/2;
  out+='<text x="13" y="'+midY.toFixed(1)+'" text-anchor="middle" font-size="11" font-weight="600" fill="#5F83A3" transform="rotate(-90 13 '+midY.toFixed(1)+')">Passengers</text>';
  // light translucent fill under Waiting (drawn first, behind both lines)
  series.forEach(function(s){if(hiddenSeries[s.label]||s.label!=="Waiting")return;
    var sm=smoothed(s); if(sm.length<2)return;
    var base=(H-B).toFixed(1);
    out+='<polygon fill="#4A90D9" fill-opacity="0.13" stroke="none" points="'+pts(s)+' '+X(sm[sm.length-1][0]).toFixed(1)+','+base+' '+X(sm[0][0]).toFixed(1)+','+base+'"/>';});
  series.forEach(function(s){if(hiddenSeries[s.label])return;var sc=cmap[s.label]||s.color;var unit="passengers";var sm=smoothed(s);
    if(sm.length===1){out+='<circle cx="'+X(sm[0][0]).toFixed(1)+'" cy="'+Y(sm[0][1]).toFixed(1)+'" r="3.5" fill="'+sc+'"/>';}
    else out+='<polyline class="series-line" data-label="'+esc(s.label)+'" fill="none" stroke="'+sc+'" stroke-width="2.3" stroke-linejoin="round" stroke-linecap="round" points="'+pts(s)+'"/>';
    var step=Math.max(1,Math.floor(sm.length/36));
    sm.forEach(function(p,j){if(j%step===0||j===sm.length-1){out+='<circle class="pt-hit" data-label="'+esc(s.label)+'" data-t="'+Math.round(s.points[j][0])+'" data-v="'+s.points[j][1]+'" data-unit="'+unit+'" data-clock="'+fmtSim(s.points[j][0])+'" cx="'+X(p[0]).toFixed(1)+'" cy="'+Y(p[1]).toFixed(1)+'" r="9" fill="transparent"><title>'+esc(s.label)+' \u00b7 '+fmtSim(s.points[j][0])+' \u00b7 '+s.points[j][1]+' '+unit+'</title></circle>';}});});
  out+='<circle id="hover-dot" r="5" fill="none" stroke="#173B63" stroke-width="2.5" style="opacity:0;pointer-events:none"/>';
  out+='</svg></div></div>';
  return out;
}
function render(p){
  payload=p; var c=document.getElementById("content");
  var pill=document.getElementById("status-pill");
  pill.textContent=p.status_text||"—"; pill.className="pill "+(p.status_class||"");
  var runs=document.getElementById("runs");
  runs.innerHTML=(p.runs||[]).map(function(r){
    return '<button class="'+(r.run_id===p.selected_run_id?"selected":"")+'" data-run="'+esc(r.run_id)+'">'+esc(r.label)+'</button>';}).join("");
  runs.querySelectorAll("button").forEach(function(b){b.addEventListener("click",function(){if(bridge)bridge.select_run(b.dataset.run);});});
  var lf=document.getElementById("level-filter");
  if(lf.options.length===0&&(p.levels||[]).forEach(function(lv,i){var o=document.createElement("option");o.textContent=lv;o.value=lv;lf.appendChild(o);}),lf){lf.value=p.level_filter||"All simulations";}
  if(p.error){c.innerHTML='<div class="notice">'+esc(p.error)+'</div>';return;}
  if(!p.view){c.innerHTML='<div class="empty">'+esc(p.empty_text||"No results.")+'</div>';return;}
  var v=p.view, out="";
  out+='<div><h2 style="margin-top:0">'+esc(v.title)+'</h2><div class="muted">'+esc(v.line)+'</div></div>';
  if(v.notice) out+='<div class="notice">'+esc(v.notice)+'</div>';
  if(v.partial_banner){out+='<div class="partial-banner"><span class="info-icon">i</span><span>'+esc(v.partial_banner)+'</span></div>';}
  if(v.hero){out+='<div class="hero">'+v.hero.map(function(k,i){var kc=["#173B63","#3478B8","#173B63","#3478B8"][i%4];return '<div class="card kpi" title="'+esc(k.sub)+'"><div class="label" style="color:'+kc+'">'+esc(k.label)+'</div><div class="value" style="color:'+(k.value==="Unavailable"?"#8A97A5":kc)+'">'+esc(k.value)+'</div><div class="sub">'+esc(k.sub)+'</div></div>';}).join("")+'</div>';}
  if(v.supporting) out+='<div class="muted">'+esc(v.supporting)+'</div>';
  if(v.passenger_stats){out+='<h2>Passenger Performance</h2><div class="stats" style="grid-template-columns:repeat('+gridCols(v.passenger_stats.length)+',1fr)">'+v.passenger_stats.map(function(s){return '<div class="stat" title="'+esc(s.sub||"")+'"><div class="label">'+esc(s.label)+'</div><div class="value">'+esc(s.value)+'</div><div class="sub">'+esc(s.sub||"")+'</div></div>';}).join("")+'</div>';}
  if(v.journey_segments){var tot=v.journey_segments.reduce(function(a,s){return a+s.value_s;},0);
    out+='<h2>Journey Breakdown</h2><div class="stacked">'+v.journey_segments.map(function(s){var sc={"Waiting":"#3478B8","On the bus":"#173B63","Walking":"#9FB3C8","Other":"#D8DEE6"}[s.label]||"#3478B8";return '<div style="width:'+(tot>0?100*s.value_s/tot:0)+'%;background:'+sc+';color:'+(s.label==="Walking"||s.label==="Other"?"#173B63":"#FFFFFF")+'">'+s.pct+'%</div>';}).join("")+'</div><div class="legend">'+v.journey_segments.map(function(s){var sc={"Waiting":"#3478B8","On the bus":"#173B63","Walking":"#9FB3C8","Other":"#D8DEE6"}[s.label]||"#3478B8";return '<span><span class="sw" style="background:'+sc+'"></span>'+esc(s.label)+' '+esc(s.value_min)+' · '+s.pct+'%</span>';}).join("")+'</div>';}
  if(v.bus_lines&&v.bus_lines.length){var mx=Math.max.apply(null,v.bus_lines.map(function(r){return r.boardings;}));
    var bcol={"B1":"#173B63","B2":"#3478B8","B3":"#7AA7CC"};
    out+='<h2>Passengers per Bus Line</h2>'+v.bus_lines.map(function(r){var disp=String(r.boardings)+(r.buses?" boardings \u00b7 "+r.buses+" buses recorded":" boardings");return '<div class="hbar-row bus-row" data-line="'+esc(r.line)+'" title="'+esc(r.line+": "+disp)+'"><div class="hbar-label">'+esc(r.line)+'</div><div class="hbar-track"><div class="hbar-fill" style="width:'+pct(r.boardings,mx)+'%;background:'+(bcol[r.line]||"#3478B8")+'"></div></div><div class="hbar-val">'+esc(disp)+'</div></div>';}).join("");}
  if(v.traffic_stats){out+='<h2>Traffic Performance</h2><div class="stats" style="grid-template-columns:repeat('+gridCols(v.traffic_stats.length)+',1fr)">'+v.traffic_stats.map(function(s){return '<div class="stat" title="'+esc(s.sub||"")+'"><div class="label">'+esc(s.label)+'</div><div class="value">'+esc(s.value)+'</div><div class="sub">'+esc(s.sub||"")+'</div></div>';}).join("")+'</div>';}
  if(v.reliability){var rel=v.reliability;out+='<h2>Journey Completion &amp; Reliability</h2><div class="relbar"><div class="done" style="width:'+(rel.completion_pct!=null?rel.completion_pct:0)+'%"></div></div><div class="muted">'+esc(rel.text)+'</div>';}
  out+=renderSeries(v.series,"Passenger Trends",payload.clock);
  if(v.stop_rows&&v.stop_rows.length){var shown=expanded?v.stop_rows:v.stop_rows.slice(0,5);
    var mx2=Math.max.apply(null,shown.map(function(r){return r.mean_min;}));
    out+='<h2>'+(expanded?"Waiting Time by Stop":"Longest Waiting Stops")+'</h2><div class="muted">'+esc(v.stop_subtitle)+' Click a stop for details.</div>'+
      shown.map(function(r,i){return '<div class="hbar-row stop-row" data-i="'+i+'" title="'+esc(r.display)+'"><div class="hbar-label">'+esc(r.name)+'</div><div class="hbar-track"><div class="hbar-fill" style="width:'+pct(r.mean_min,mx2)+'%;background:#3478B8"></div></div><div class="hbar-val">'+esc(r.display)+'</div></div>';}).join("")+
      '<div id="stop-detail" style="display:none"></div>'+
      '<button id="stop-toggle">'+(expanded?"Show Top 5 Only":"View All Stops")+'</button>';}
  if(v.waiting_hist){out+='<h2>Passenger Waiting-Time Distribution</h2><div class="hist">'+v.waiting_hist.map(function(b){return '<div class="hist-col"><div class="hist-top">'+esc(b.top)+'</div><div class="hist-bar" style="height:'+pct(b.count,v.hist_max)+'%;background:#3478B8"></div></div>';}).join("")+'</div><div class="hist-labels">'+v.waiting_hist.map(function(b){return '<span>'+esc(b.label)+'</span>';}).join("")+'</div><div class="axis">'+esc(v.waiting_hist_axis||'Total passenger waiting time (minutes) · completed passengers (count)')+'</div>';}
  if(v.journey_hist){out+='<h2>Passenger Journey Duration</h2><div class="hist">'+v.journey_hist.map(function(b){return '<div class="hist-col"><div class="hist-top">'+esc(b.top)+'</div><div class="hist-bar" style="height:'+pct(b.count,v.hist_max)+'%;background:#173B63"></div></div>';}).join("")+'</div><div class="hist-labels">'+v.journey_hist.map(function(b){return '<span>'+esc(b.label)+'</span>';}).join("")+'</div><div class="axis">Journey duration (minutes) · completed journeys (count)</div>';}
  if(p.status_text&&p.status_text.indexOf("Provisional")>=0){
    if(!v.stop_rows||!v.stop_rows.length) out+='<h2>Waiting Time by Stop</h2><div class="muted">'+esc(v.stop_waiting_unavailable_text||'Stop-level waiting data is not available in the provisional snapshot.')+'</div>';
    if(!v.waiting_hist) out+='<h2>Passenger Waiting-Time Distribution</h2><div class="muted">'+esc(v.waiting_hist_unavailable_text||'Waiting-time distribution is not available in the provisional snapshot.')+'</div>';
  }
  if(v.findings&&v.findings.length){out+='<h2>Key Findings</h2>'+v.findings.map(function(f){return '<div class="finding"><span class="dot">●</span> '+esc(f.text)+'</div>';}).join("");}
  /* Technical Details intentionally not rendered in the hybrid dashboard (Phase 2.3);
     groups/provenance remain in the payload, records, and exports. */
  c.innerHTML=out;
  if(!window.matchMedia("(prefers-reduced-motion: reduce)").matches){document.querySelectorAll(".kpi .value").forEach(function(el){var t=el.textContent.trim();var m=t.match(/^([\d,]+\.?\d*)(.*)$/);if(!m||t.indexOf("/")>=0)return;var target=parseFloat(m[1].replace(/,/g,""));if(isNaN(target))return;var dec=(m[1].split(".")[1]||"").length;var suf=m[2]||"";var t0=performance.now();function step(now){var k=Math.min(1,(now-t0)/650);var val=target*(1-Math.pow(1-k,3));el.textContent=val.toLocaleString(undefined,{minimumFractionDigits:dec,maximumFractionDigits:dec})+suf;if(k<1)requestAnimationFrame(step);}requestAnimationFrame(step);});}
  document.querySelectorAll(".series-legend button").forEach(function(b){b.addEventListener("click",function(){var s=(payload.view.series||[])[+b.dataset.series];if(s){hiddenSeries[s.label]=!hiddenSeries[s.label];render(payload);}});});
  document.querySelectorAll(".stop-row").forEach(function(row){row.addEventListener("click",function(){
    var r=(payload.view.stop_rows||[])[+row.dataset.i]; var d=document.getElementById("stop-detail"); if(!r||!d)return;
    d.style.display="block";
    d.innerHTML="<strong>"+esc(r.name)+"</strong> \u00b7 Average waiting time: "+esc(r.display)+" \u00b7 Passengers observed: "+r.n+" \u00b7 "+esc(r.basis||"Based on completed journeys only; stops with very few observations should be interpreted cautiously.");
  });});
  document.querySelectorAll(".bus-row").forEach(function(row){
    row.addEventListener("mouseenter",function(){document.querySelectorAll(".bus-row").forEach(function(o){o.classList.toggle("dim",o!==row);});});
    row.addEventListener("mouseleave",function(){document.querySelectorAll(".bus-row").forEach(function(o){o.classList.remove("dim");});});
  });
  var tip=document.getElementById("chart-tooltip");
  document.querySelectorAll(".pt,.pt-hit").forEach(function(pt){
    pt.addEventListener("mouseenter",function(ev){if(!tip)return;
      tip.textContent=pt.dataset.label+" \u00b7 "+(pt.dataset.clock||("t="+pt.dataset.t+"s"))+" \u00b7 "+pt.dataset.v+" "+pt.dataset.unit;tip.style.opacity="1";
      var dot=document.getElementById("hover-dot");
      if(dot){dot.setAttribute("cx",pt.getAttribute("cx"));dot.setAttribute("cy",pt.getAttribute("cy"));dot.style.opacity="1";}
      document.querySelectorAll(".series-line").forEach(function(pl){pl.style.opacity=(pl.dataset.label===pt.dataset.label)?"1":"0.28";});});
    pt.addEventListener("mousemove",function(ev){if(!tip)return;tip.style.left=(ev.clientX+14)+"px";tip.style.top=(ev.clientY+14)+"px";});
    pt.addEventListener("mouseleave",function(){if(tip)tip.style.opacity="0";var dot=document.getElementById("hover-dot");if(dot)dot.style.opacity="0";document.querySelectorAll(".series-line").forEach(function(pl){pl.style.opacity="1";});});
  });
  var showAll=document.getElementById("show-all-series");
  if(showAll) showAll.addEventListener("click",function(){Object.keys(hiddenSeries).forEach(function(k){delete hiddenSeries[k];});render(payload);});
  var tg=document.getElementById("stop-toggle");
  if(tg) tg.addEventListener("click",function(){expanded=!expanded;render(payload);});
}
document.getElementById("browse-btn").addEventListener("click",function(){
  var r=document.getElementById("runs"); r.classList.toggle("open");
  var w=document.getElementById("level-filter-wrap"); w.style.display=r.classList.contains("open")?"inline-flex":"none";
  this.textContent=r.classList.contains("open")?"Hide Saved Runs":"Browse Saved Runs";
  this.classList.toggle("active",r.classList.contains("open"));});
document.getElementById("level-filter").addEventListener("change",function(){if(bridge)bridge.set_level_filter(this.value);});
window.renderResults=function(p){try{render(p);}catch(e){var c=document.getElementById("content");if(c)c.innerHTML='<div class="notice">Render error: '+esc(e.message)+'</div>';}};
try{new QWebChannel(qt.webChannelTransport,function(ch){bridge=ch.objects.bridge;bridge.payload_ready.connect(function(s){try{window.renderResults(JSON.parse(s));}catch(e){}});try{bridge.client_ready();}catch(e){}});}catch(e){}
</script></body></html>
"""


class _HybridBridge(QObject):
    """Qt<->JS boundary: Python pushes payloads, JS sends intents only."""

    payload_ready = Signal(str)

    def __init__(self, page: "HybridResultsPage") -> None:
        super().__init__(page)
        self._page = page

    @Slot()
    def client_ready(self) -> None:
        """JS side finished defining window.renderResults: flush pending."""
        self._page._on_js_ready()

    @Slot(str)
    def select_run(self, run_id: str) -> None:
        self._page.show_run(run_id)

    @Slot(str)
    def set_level_filter(self, label: str) -> None:
        self._page._set_level_filter(label)

    @Slot(str)
    def export_run(self, kind: str) -> None:
        self._page._export_current(kind)


class HybridResultsPage(QWidget):
    """Hybrid Results Dashboard with native-widget fallback."""

    back_to_live_requested = Signal()  # provisional view -> resume live session (shell-owned)

    def __init__(self, parent: QWidget | None = None, *, allow_webengine: bool = True) -> None:
        super().__init__(parent)
        self._store_error: str | None = None
        self._records: list = []
        self._record_by_index: dict[int, Any] = {}
        self._view_cache: dict[str, Any] = {}
        self._current_record = None
        self._current_view: dict[str, Any] | None = None
        self._level_filter = "All simulations"
        self._web_failed = False
        self._js_ready = False
        self._pending_payload_text: str | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Back-to-live control (visible only in provisional mode)
        self._back_btn = QPushButton("← Back to Live Visualization")
        self._back_btn.setObjectName("SecondaryButton")
        self._back_btn.setVisible(False)
        self._back_btn.clicked.connect(lambda: self.back_to_live_requested.emit())
        root.addWidget(self._back_btn)

        # Native fallback (also the data/logic reference implementation).
        self._native = ResultsPage(self)
        self._native.setVisible(False)
        root.addWidget(self._native, stretch=1)

        self._web_view = None
        self._bridge: _HybridBridge | None = None
        self._channel = None
        use_web = allow_webengine and QWebEngineView is not None
        if use_web:
            try:
                self._web_view = QWebEngineView(self)
                self._bridge = _HybridBridge(self)
                self._channel = QWebChannel(self._web_view.page())
                self._channel.registerObject("bridge", self._bridge)
                self._web_view.page().setWebChannel(self._channel)
                self._web_view.loadFinished.connect(self._on_load_finished)
                root.addWidget(self._web_view, stretch=1)
                self._web_view.setHtml(_HTML)
            except Exception:
                self._web_failed = True
                self._web_view = None
        if self._web_view is None:
            self._activate_fallback(
                "Qt WebEngine is unavailable"
                + (f" ({_WEBENGINE_IMPORT_ERROR})" if _WEBENGINE_IMPORT_ERROR else "")
                + "; showing the native Results Dashboard."
            )
        self.refresh()

    # ── fallback ───────────────────────────────────────────────────────────
    def _activate_fallback(self, reason: str) -> None:
        self._web_failed = True
        if self._web_view is not None:
            self._web_view.hide()
        self._native.setVisible(True)
        banner = QLabel(f"Hybrid view unavailable — native Results Dashboard shown. ({reason})")
        banner.setWordWrap(True)
        banner.setStyleSheet("background:#173B63;color:#F4F0E6;padding:8px 14px;font-weight:700;")
        self.layout().insertWidget(0, banner)

    def shutdown_webengine(self) -> None:
        """Delete the WebEngine view/page before QApplication teardown.

        QtWebEngine pages must not outlive interpreter shutdown ordering;
        disposing explicitly (called from shell close paths and tests)
        avoids a native crash on process exit.
        """
        view = getattr(self, "_web_view", None)
        if view is None:
            return
        self._web_view = None
        self._bridge = None
        self._channel = None
        layout = self.layout()
        if layout is not None:
            layout.removeWidget(view)
        view.hide()
        view.deleteLater()
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def closeEvent(self, event: Any) -> None:  # noqa: N802
        self.shutdown_webengine()
        super().closeEvent(event)

    def _on_load_finished(self, ok: bool) -> None:
        if not ok:
            self._activate_fallback("HTML page failed to load.")
            return
        # Push now and again shortly after: the QWebChannel JS object may
        # connect moments after loadFinished, and a missed first push
        # would leave the dashboard on its loading placeholder. The payload
        # is built (and serialized) once; the delayed retry redelivers the
        # identical text instead of rebuilding it from the run store.
        from PySide6.QtCore import QTimer

        text = json.dumps(
            self._build_payload_for_current(), ensure_ascii=False, default=str
        )
        self._deliver_payload_text(text)
        QTimer.singleShot(150, lambda: self._deliver_payload_text(text))

    # ── data loading (mirrors native page lifecycle) ───────────────────────
    def _load_records(self) -> list:
        try:
            store = _run_store.RunStore()
            self._store_error = None
            return store.list_runs()
        except Exception as exc:
            self._store_error = str(exc)
            return []

    def _selected_level_id(self) -> str | None:
        if self._level_filter == "All simulations":
            return None
        for lvl in _run_results.LEVEL_BY_ID.values() if hasattr(_run_results, "LEVEL_BY_ID") else []:
            if lvl.display_name == self._level_filter:
                return lvl.level_id
        return None

    def _filtered_records(self) -> list:
        level_id = self._selected_level_id()
        out = []
        for record in self._load_records():
            if level_id is None or record.level_id == level_id:
                out.append(record)
        return out

    def _set_level_filter(self, label: str) -> None:
        self._level_filter = label
        records = self._filtered_records()
        if records:
            self._show_record(records[0])
        else:
            self._current_record = None
            self._current_view = None
            self._push_payload(self._build_payload_for_current())

    def refresh(self) -> None:
        if self._back_btn.isVisible():
            return  # provisional live view stays until Back or a saved run is chosen
        self._view_cache = {}
        records = self._filtered_records()
        if self._current_record is None and records:
            self._show_record(records[0])
        elif self._current_record is not None:
            self._push_payload(self._build_payload_for_current())
        else:
            self._push_payload(self._build_payload_for_current())

    def show_provisional(self, payload: dict[str, Any]) -> None:
        """Show live provisional results (not persisted, not exported).

        The payload is built by the live viewer from the current snapshot;
        this page only renders it and offers Back-to-Live. Selecting any
        saved run (show_run/refresh) exits provisional mode.
        """
        self._current_record = None
        self._current_view = None
        self._provisional_payload = payload
        full = {
            **payload,
            "runs": self._runs_payload(),
            "levels": self._level_labels(),
            "level_filter": self._level_filter,
            "selected_run_id": None,
        }
        self._back_btn.setVisible(True)
        self._push_payload(full)
        if self._web_failed:
            # Native fallback: show the running record itself if one exists.
            try:
                self._native._add_detail_label(
                    "Provisional results are shown in the hybrid view; "
                    "the native fallback displays them only after finalization."
                )
            except Exception:
                pass

    def show_run(self, run_id: str) -> None:
        """Open one exact persisted run (same contract as the native page)."""
        self._back_btn.setVisible(False)
        try:
            record = _run_store.RunStore().get_run(run_id)
        except Exception as exc:
            self._store_error = str(exc)
            record = None
        if record is None:
            self._current_record = None
            self._current_view = None
            self._push_payload({
                "error": f"Run record {run_id} could not be loaded from the run store.",
                "status_text": "Unavailable", "status_class": "error",
                "runs": self._runs_payload(), "levels": self._level_labels(),
                "level_filter": self._level_filter, "selected_run_id": None,
            })
            if self._web_failed:
                self._native._clear_detail()
                self._native._add_detail_label(
                    f"Run record {run_id} could not be loaded from the run store."
                )
            return
        self._show_record(record)

    def show_run_error(self, run_id: str, error_text: str) -> None:
        self._current_record = None
        self._current_view = None
        self._push_payload({
            "error": f"Run {run_id} was saved successfully, but its dashboard could not be displayed. "
                     f"Display error: {error_text} The persisted record is available via Browse historical runs.",
            "status_text": "Error", "status_class": "error",
            "runs": self._runs_payload(), "levels": self._level_labels(),
            "level_filter": self._level_filter, "selected_run_id": None,
        })
        # Keep the native fallback in sync for the error state as well.
        try:
            self._native.show_run_error(run_id, error_text)
        except Exception:
            pass

    def _show_record(self, record) -> None:
        view = build_run_view(record)
        self._current_record = record
        self._current_view = view
        self._view_cache[record.run_id] = view
        try:  # keep the native fallback in sync (best-effort, never fatal)
            self._native._show_record(record)
        except Exception:
            pass
        self._push_payload(self._build_payload_for_current())

    # ── payload preparation (Python-only calculations) ─────────────────────
    def _level_labels(self) -> list[str]:
        try:
            from .results_page import _registry

            return ["All simulations"] + [lvl.display_name for lvl in _registry.LEVELS]
        except Exception:
            return ["All simulations"]

    def _runs_payload(self) -> list[dict[str, Any]]:
        records = self._filtered_records()
        self._record_by_index = {i: r for i, r in enumerate(records)}
        out = []
        for rec in records:
            info = _run_results.classify_record(rec)
            suffix = " · artefact" if info["classification"] == "artifact_excluded" else ""
            label = f"{rec.level_id} · {_run_results.scenario_label(rec)} · {rec.completion_status}{suffix}"
            out.append({"run_id": rec.run_id, "label": label})
        return out

    def _on_js_ready(self) -> None:
        self._js_ready = True
        if self._pending_payload_text is not None and self._web_view is not None:
            text = self._pending_payload_text
            self._pending_payload_text = None
            try:
                self._web_view.page().runJavaScript(f"if(window.renderResults)window.renderResults({text})")
            except Exception:
                pass

    def _push_payload(self, payload: dict[str, Any]) -> None:
        text = json.dumps(payload, ensure_ascii=False, default=str)
        self._deliver_payload_text(text)

    def _deliver_payload_text(self, text: str) -> None:
        """Emit/deliver already-serialized payload text (latest wins)."""
        self._pending_payload_text = text  # latest wins until JS confirms ready
        if self._bridge is not None:
            self._bridge.payload_ready.emit(text)
        if self._web_view is not None:
            # Direct JS call as well: signal delivery alone raced with
            # channel connection on first load (placeholder stuck).
            # Guarded by typeof so an early call can never raise
            # "window.renderResults is not a function"; the pending
            # payload is flushed again on client_ready.
            try:
                self._web_view.page().runJavaScript(f"if(window.renderResults)window.renderResults({text})")
            except Exception:
                pass

    def _build_payload_for_current(self) -> dict[str, Any]:
        if getattr(self, "_back_btn", None) is not None and self._back_btn.isVisible() and getattr(self, "_provisional_payload", None):
            return {
                **self._provisional_payload,
                "runs": self._runs_payload(),
                "levels": self._level_labels(),
                "level_filter": self._level_filter,
                "selected_run_id": None,
            }
        _cfg_secs = None
        if self._current_record is not None:
            _cfg_secs = (self._current_record.run_configuration or {}).get("simulation_duration_s")
        base: dict[str, Any] = {
            "runs": self._runs_payload(),
            "levels": self._level_labels(),
            "level_filter": self._level_filter,
            "selected_run_id": self._current_record.run_id if self._current_record else None,
            "clock": {"start_s": _CLOCK_START_S, "span_s": _CLOCK_SPAN_S,
                      "end_s": float(_cfg_secs) if isinstance(_cfg_secs, (int, float)) and float(_cfg_secs) > 0 else 7200.0},
        }
        if self._store_error:
            return {**base, "error": f"Run store unavailable: {self._store_error}",
                    "status_text": "Unavailable", "status_class": "error", "view": None}
        record, view = self._current_record, self._current_view
        if record is None or view is None:
            return {**base,
                    "empty_text": "No recorded runs yet. Complete a simulation, then return here to inspect its persisted results.",
                    "status_text": "No runs", "status_class": "", "view": None}
        status_text = {
            "valid_completed": "Completed", "partial_stopped": "Stopped — Partial",
            "failed": "Failed", "running": "In Progress", "artifact_excluded": "Excluded Artefact",
        }.get(view["classification"], view["status"])
        status_class = "partial" if view["classification"] == "partial_stopped" else (
            "failed" if view["classification"] == "failed" else "")
        payload_view: dict[str, Any] = {
            "title": "Simulation Results",
            "line": self._native._header_line(record, view),
        }
        if view["classification"] == "artifact_excluded":
            payload_view["notice"] = (
                "This record is excluded from analytics: it is a Level 4 mount artefact "
                "(SimPy engine run stored under the Level 4 level), not a deterministic "
                "timetable result. The record itself is preserved unchanged in the store."
            )
            return {**base, "status_text": status_text, "status_class": status_class, "view": payload_view}
        is_l4 = view["level_id"] == "x_junction"
        svc = view.get("passenger_service")
        if is_l4:
            payload_view["notice"] = (
                "Passenger demand and passenger-service metrics: Not simulated. "
                "Level 4 is a deterministic timetable/junction model."
            )
            cards = {c["key"]: c for g in view["groups"] for c in g["cards"]}

            def disp(key):
                c = cards.get(key)
                return c["display"] if c and c.get("raw") is not None else "Unavailable"

            done, total = disp("completed_trips"), disp("departed_trips_by_time")
            payload_view["hero"] = [
                {"label": "Completed bus trips", "value": f"{done} / {total}" if total != "Unavailable" else done,
                 "sub": "trips completed of departed by horizon", "color": "#37B69D"},
                {"label": "Average signal waiting time", "value": disp("avg_signal_wait_s"),
                 "sub": "per eligible junction entry", "color": "#3478B8"},
                {"label": "Minimum completed layover", "value": disp("min_layover_min"),
                 "sub": "completed layovers", "color": "#3478B8"},
                {"label": "Completed layovers", "value": disp("completed_layover_count"),
                 "sub": "layovers completed in horizon", "color": "#3478B8"},
            ]
        else:
            hero = passenger_hero_values(view, svc)
            payload_view["hero"] = self._hero_cells(view, hero)
            if view["level_id"] != "level5":
                parts = []
                if hero["median_wait_s"] is not None:
                    parts.append(f"Median waiting {format_minutes(hero['median_wait_s'])}")
                if hero["max_wait_s"] is not None:
                    parts.append(f"Longest waiting {format_minutes(hero['max_wait_s'])}")
                if hero["journey_p95_s"] is not None:
                    parts.append(f"Journey p95 {format_minutes(hero['journey_p95_s'])}")
                if hero["avg_in_vehicle_s"] is not None:
                    parts.append(f"Average in-vehicle time {format_minutes(hero['avg_in_vehicle_s'])}")
                if hero["avg_walking_s"] is not None:
                    parts.append(f"Average walking time {format_minutes(hero['avg_walking_s'])} (simulation records)")
                if hero["peak_queue"] is not None:
                    parts.append(f"Peak waiting queue {hero['peak_queue']:,.0f} passengers")
                payload_view["supporting"] = "  ·  ".join(parts)
            segments = journey_breakdown_segments(hero)
            if segments and view["level_id"] == "level5":
                payload_view["journey_segments"] = [
                    {"label": lab, "value_s": val, "pct": pct_, "color": col,
                     "value_min": format_minutes(val)}
                    for lab, val, col, pct_ in segments
                ]
            # stop rows (approved names only, via prepared helper)
            is_l5 = view["level_id"] == "level5"
            rows_all = prepare_stop_rows(svc, is_l5=is_l5)
            if rows_all:
                payload_view["stop_rows"] = [
                    {"name": name, "mean_min": mean_min, "n": n,
                     "display": f"{mean_min:.1f} min · {n} passengers" if is_l5 else f"{mean_min:.1f} min · n={n}"}
                    for name, mean_min, n in rows_all
                ]
                payload_view["stop_subtitle"] = (
                    "Average waiting time before boarding · stops with at least 3 observed passengers" if is_l5
                    else f"Average waiting time before boarding (minutes) · completed journeys · Source: engine passenger records."
                )
            perf = view.get("bus_performance")
            if perf:
                payload_view["bus_lines"] = [
                    {"line": str(e["line"]), "boardings": int(e["boardings"]),
                     "color": {"B1": "#F59E0B", "B2": "#06B6D4", "B3": "#E879F9"}.get(str(e["line"]), "#37B69D")}
                    for e in perf["lines"]
                ]
            # histograms (bins prepared in Python)
            obs_w = (svc or {}).get("waiting_observations_s") or []
            obs_j = (svc or {}).get("journey_observations_s") or []
            hist_max = 0
            if obs_w:  # all levels: distribution chart whenever observations exist
                bins = waiting_histogram_bins([float(v) for v in obs_w])
                payload_view["waiting_hist"] = [
                    {"label": lab, "count": c, "top": f"{c} · {p:.1f}%"} for lab, c, p in bins]
                hist_max = max(hist_max, max((c for _l, c, _p in bins), default=0))
            if obs_j:
                bins = journey_histogram_bins([float(v) for v in obs_j])
                payload_view["journey_hist"] = [
                    {"label": lab, "count": c, "top": str(c)} for lab, c in bins]
                hist_max = max(hist_max, max((c for _l, c in bins), default=0))
            payload_view["hist_max"] = hist_max or 1
            payload_view["series"] = self._series_payload(record, view)
            if view["level_id"] != "level5":
                payload_view["findings"] = [
                    {"color_key": k, "text": t} for k, t in concise_findings(view, svc)]
        # Phase 2.5 Step 1: prominent partial-run banner (computed from record)
        if view["classification"] == "partial_stopped":
            _sim = (record.available_metrics or {}).get("sim_time_s")
            _cfg = (record.run_configuration or {}).get("simulation_duration_s")
            if isinstance(_sim, (int, float)) and isinstance(_cfg, (int, float)) and float(_cfg) > 0 and float(_sim) < float(_cfg):
                _cfg_min_val = float(_cfg) / 60.0
                _cfg_min = f"{_cfg_min_val:.0f}" if float(_cfg_min_val).is_integer() else f"{_cfg_min_val:.1f}"
                payload_view["partial_banner"] = (
                    f"Partial run: stopped at {float(_sim) / 60.0:.1f} of {_cfg_min} min. "
                    "These statistics are a snapshot of the stopped run, not a full-day result."
                )
        # ── Phase 2.2 analytics sections (Python-prepared, presentation-only JS) ──
        if not is_l4:
            summary = (record.metadata or {}).get("passenger_summary") or {}
            cards_all = {c["key"]: c for g in view["groups"] for c in g["cards"]}

            def _disp(key: str) -> str:
                c = cards_all.get(key)
                return c["display"] if c else "Unavailable"

            def _cnt(container: dict, key: str) -> str:
                value = container.get(key)
                return f"{int(value):,}" if isinstance(value, (int, float)) and not isinstance(value, bool) else "Unavailable"

            svc_w = (svc or {}).get("waiting_s") or {}
            payload_view["passenger_stats"] = [
                {"label": "Still Waiting at Run End", "value": _cnt(summary, "still_waiting_at_end"), "sub": "passengers still at stops when the run ended"},
                {"label": "Still Onboard at Run End", "value": _cnt(summary, "still_onboard_at_end"), "sub": "passengers still riding when the run ended"},
                {"label": "Still Walking at Run End", "value": _cnt(summary, "still_walking_at_end"), "sub": "passengers still walking to a stop or destination"},
                {"label": "Longest Recorded Wait", "value": format_minutes(svc_w.get("max")) if isinstance(svc_w.get("max"), (int, float)) else "Unavailable", "sub": "maximum over completed journeys"},
                {"label": "Average Wait per Boarding", "value": format_minutes((svc or {}).get("avg_wait_per_boarding_s")) if isinstance((svc or {}).get("avg_wait_per_boarding_s"), (int, float)) else "Unavailable", "sub": "mean wait for each boarding event"},
            ]
            peak_vehicles = "Unavailable"
            for item in payload_view.get("series") or []:
                if item.get("label") == "Vehicles in network" and item.get("points"):
                    peak_vehicles = f"{max(float(pt[1]) for pt in item['points']):,.0f}"
            payload_view["traffic_stats"] = [
                {"label": "Average Car Speed", "value": _disp("car_mean_speed_mps"), "sub": "cars only, at run end"},
                {"label": "Average Car Waiting Time", "value": _disp("car_mean_wait_s"), "sub": "cars only, at run end"},
                {"label": "Vehicles Arrived (Total)", "value": _disp("arrived_total"), "sub": "cumulative completed vehicle trips"},
                {"label": "Cars in Network at End", "value": _disp("active_cars"), "sub": "at the moment the run ended"},
                {"label": "Peak Vehicles in Network", "value": peak_vehicles, "sub": "maximum from the recorded vehicle time series"},
            ]
            all_cards = [c for g in view["groups"] for c in g["cards"]]
            n_avail = sum(1 for c in all_cards if c["state"] == "available")
            n_unavail = sum(1 for c in all_cards if c["state"] == "unavailable")
            sim_reached = cards_all.get("sim_time_s", {}).get("raw") if cards_all.get("sim_time_s") else None
            cfg_secs = (record.run_configuration or {}).get("simulation_duration_s")
            coverage = None
            if isinstance(sim_reached, (int, float)) and isinstance(cfg_secs, (int, float)) and float(cfg_secs) > 0:
                coverage = 100.0 * float(sim_reached) / float(cfg_secs)
            completed_n = summary.get("completed_total")
            departed_n = summary.get("departed_total")
            comp_pct = None
            if isinstance(completed_n, (int, float)) and isinstance(departed_n, (int, float)) and float(departed_n) > 0:
                comp_pct = round(100.0 * float(completed_n) / float(departed_n), 1)
            rel_bits = []
            if comp_pct is not None:
                rel_bits.append(f"{int(completed_n):,} of {int(departed_n):,} departed passengers completed ({comp_pct:.1f}%)")
            failed_n = summary.get("failed_removed_total")
            rel_bits.append(f"Failed or removed passengers: {_cnt(summary, 'failed_removed_total')}")
            if coverage is not None:
                rel_bits.append(
                    f"Simulation coverage {coverage:.1f}% of configured duration"
                    + (" — partial run, results cover the elapsed portion only" if coverage < 99.95 else " — full configured duration")
                )
            rel_bits.append(f"Metric availability: {n_avail} available · {n_unavail} unavailable (of {len(all_cards)} recorded metrics)")
            # (partial-run warning lives in the top banner — not duplicated here)
            payload_view["reliability"] = {
                "completion_pct": comp_pct,
                "text": " · ".join(rel_bits),
            }
            # enrich bus lines with buses count (already-recorded field)
            for bl in payload_view.get("bus_lines") or []:
                match = next((r for r in (perf or {}).get("lines", []) if str(r.get("line")) == bl["line"]), None) if perf else None
                if match is not None:
                    bl["buses"] = int(match.get("buses") or 0)
        # series must exist before traffic peak calc in the L5 branch above;
        # (computed earlier in this method via _series_payload)
        # technical groups (presentation-filtered exactly like the native page)
        groups = []
        for group in view["groups"]:
            if group["title"] in _HIDDEN_GROUPS:
                continue
            groups.append({
                "title": group["title"],
                "cards": [
                    {"label": c["label"], "display": c["display"], "state": c["state"]}
                    for c in group["cards"]
                ],
            })
        payload_view["groups"] = groups
        payload_view["provenance"] = (
            f"Engine provenance: {view['provenance_engine']} · Run ID: {view['run_id']} · "
            f"Started {(view['started_at_utc'] or '—')[:19]} · Wall duration "
            f"{view['duration_s'] if view['duration_s'] is not None else '—'} s"
            + "".join(f" · {lab}: {val}" for lab, val in view["config_summary"])
        )
        return {**base, "status_text": status_text, "status_class": status_class, "view": payload_view}

    def _hero_cells(self, view: dict, hero: dict[str, Any]) -> list[dict[str, Any]]:
        is_l5 = view["level_id"] == "level5"
        eligible = hero["eligible"]
        comp, dep = hero["completed"], hero["departed"]
        comp_value = f"{comp} of {dep}" if (comp is not None and dep is not None) else "Unavailable"
        if is_l5:
            over = f"over {eligible} passengers" if eligible is not None else "over completed passengers"
            rate = hero["completion_rate_pct"]
            comp_sub = f"{rate:.1f}% of departed passengers completed" if rate is not None else "passengers who departed"
            return [
                {"label": "Average Passenger Waiting Time", "value": format_minutes(hero["avg_wait_s"]), "sub": f"Mean wait before boarding, {over}", "color": "#C89D54"},
                {"label": "Average Journey Duration", "value": format_minutes(hero["avg_journey_s"]), "sub": f"Door-to-door, mean over completed journeys", "color": "#60A5FA"},
                {"label": "95th-Percentile Waiting Time", "value": format_minutes(hero["p95_wait_s"]), "sub": "95% of completed passengers waited less than this", "color": "#C89D54"},
                {"label": "Completed journeys", "value": comp_value, "sub": comp_sub, "color": "#60A5FA"},
            ]
        n_text = f"n={eligible} completed journeys" if eligible is not None else "completed journeys"
        comp_sub = "passenger cohort (≠ duration coverage)"
        if hero["completion_rate_pct"] is not None:
            comp_sub = f"derived cohort rate {hero['completion_rate_pct']:.1f}%"
        return [
            {"label": "Average passenger waiting time", "value": format_minutes(hero["avg_wait_s"]),
             "sub": f"Mean total waiting before boarding · {n_text}", "color": "#E5A94E"},
            {"label": "Completed passenger journeys", "value": comp_value, "sub": comp_sub, "color": "#37B69D"},
            {"label": "Average passenger journey duration", "value": format_minutes(hero["avg_journey_s"]),
             "sub": f"Mean door-to-door · {n_text}", "color": "#60A5FA"},
            {"label": "95th-percentile waiting time", "value": format_minutes(hero["p95_wait_s"]),
             "sub": f"95th percentile total waiting · {n_text}", "color": "#E5A94E"},
        ]

    def _series_payload(self, record, view: dict) -> list[dict[str, Any]]:
        run_dir = (record.metadata or {}).get("run_directory") if record else None
        if not run_dir or view["level_id"] != "level5":
            return []
        out: list[dict[str, Any]] = []
        try:
            pinfo = Path(str(run_dir)) / "personinfo.xml"
            if pinfo.is_file():
                waiting, onboard = _run_results.passenger_series_from_personinfo(pinfo)

                def _thin(pts, cap=300):
                    if len(pts) <= cap:
                        return [[float(t), float(v)] for t, v in pts]
                    step = (len(pts) + cap - 1) // cap
                    return [[float(t), float(v)] for t, v in pts[::step]]

                if len(waiting) >= 2:
                    out = [
                        {"points": _thin(waiting), "color": "#C89D54", "label": "Waiting"},
                        {"points": _thin(onboard), "color": "#37B69D", "label": "Onboard"},
                    ]
        except Exception:
            pass
        # Vehicles-in-network series from the run's own summary.xml
        # (loaded - arrived per step), prepared in Python like the native page.
        try:
            import xml.etree.ElementTree as ET

            summary_path = Path(str(run_dir)) / "summary.xml"
            if summary_path.is_file():
                steps = []
                for step in ET.parse(summary_path).getroot().findall("step"):
                    loaded = float(step.attrib.get("loaded", 0) or 0)
                    arrived = float(step.attrib.get("arrived", 0) or 0)
                    steps.append((float(step.attrib.get("time", 0) or 0), loaded - arrived))
                if len(steps) > 300:
                    stride = (len(steps) + 299) // 300
                    steps = steps[::stride]
                if len(steps) >= 2:
                    out.append({"points": [[float(t), float(v)] for t, v in steps],
                                "color": "#7AA7CC", "label": "Vehicles in network"})
        except Exception:
            pass
        return out

    # ── export (Python-owned, existing shared functions) ───────────────────
    def _export_to(self, kind: str, target: str) -> bool:
        if self._current_record is None or self._current_view is None:
            return False
        path = Path(target)
        if kind == "json":
            _run_results.export_record_json(self._current_record, path)
        else:
            _run_results.export_metrics_csv(self._current_record, self._current_view, path)
        return True

    def _export_current(self, kind: str) -> None:
        if self._current_record is None:
            return
        if kind == "json":
            target, _ = QFileDialog.getSaveFileName(
                self, "Export record (JSON)",
                f"run_{self._current_record.run_id[:8]}.json", "JSON (*.json)")
        else:
            target, _ = QFileDialog.getSaveFileName(
                self, "Export metrics (CSV)",
                f"run_{self._current_record.run_id[:8]}_metrics.csv", "CSV (*.csv)")
        if target:
            self._export_to(kind, target)
