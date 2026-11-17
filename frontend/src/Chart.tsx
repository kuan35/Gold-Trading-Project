import {historyDateInput} from './historyBrowserModel';
import {useComparisonSync} from './chartComparisonSync';
import {chartTheme} from './chartTheme';
import {useEffect,useRef,useState,type ReactNode} from 'react';
import {CandlestickSeries,ColorType,createChart,createSeriesMarkers,HistogramSeries,LineSeries,type UTCTimestamp,type ISeriesMarkersPluginApi,type IPriceLine,type ISeriesApi,type Time} from 'lightweight-charts';
import type {Bar,Marker} from './types';import {displayMarker,pinnedToPrice} from './chartMarkers';
export type TradeLink={from:{time:number;price:number};to:{time:number;price:number};color:string};
import ChartWorkspaceTools,{type ChartRuntime} from './ChartWorkspaceTools';
const EMPTY_MARKERS:Marker[]=[];const EMPTY_IDS:string[]=[];
type Props={timeZone?:'UTC'|'Taiwan';bars:Array<Omit<Bar,'volume'>&{volume?:number}>;markers?:Marker[];light:boolean;averages?:boolean;showVolume?:boolean;focusIds?:string[];ariaLabel?:string;paddingBars?:number;onHoverTime?:(time:number|null)=>void;hoverLabel?:string;annotation?:ReactNode;logicalRange?:{from:number;to:number}|null;resetToken?:number;scope?:string;syncGroup?:string;syncAnchor?:number;onHistoryEdge?:(edge:'before'|'after')=>void;link?:TradeLink|null};
export default function Chart({link=null,timeZone,onHistoryEdge,onHoverTime,hoverLabel,annotation,logicalRange,resetToken=0,bars,markers=EMPTY_MARKERS,light,averages=true,showVolume=true,focusIds=EMPTY_IDS,paddingBars=10,syncGroup,syncAnchor,ariaLabel='黃金 K 線與操作標記，時間依回放行情來源顯示',scope}:Props){
 const host=useRef<HTMLDivElement>(null),[runtime,setRuntime]=useState<ChartRuntime|null>(null),plugin=useRef<ISeriesMarkersPluginApi<Time>|null>(null),prices=useRef<IPriceLine[]>([]),linkSeries=useRef<ISeriesApi<'Line'>|null>(null),old=useRef<typeof bars>([]),fitted=useRef(false),hover=useRef(onHoverTime);
 hover.current=onHoverTime;
 const historyEdge=useRef(onHistoryEdge);historyEdge.current=onHistoryEdge;
 useComparisonSync(runtime,bars,syncGroup,syncAnchor);
 useEffect(()=>{if(!host.current)return;const p=chartTheme(light),chart=createChart(host.current,{autoSize:true,layout:{background:{type:ColorType.Solid,color:p.background},textColor:p.text,fontFamily:'Segoe UI, Microsoft JhengHei, sans-serif',fontSize:12},grid:{vertLines:{color:p.grid},horzLines:{color:p.grid}},rightPriceScale:{borderColor:p.grid},timeScale:{borderColor:p.grid,timeVisible:true,secondsVisible:false}});
  const candles=chart.addSeries(CandlestickSeries,{upColor:p.up,downColor:p.down,borderUpColor:p.up,borderDownColor:p.down,wickUpColor:p.up,wickDownColor:p.down,priceFormat:{type:'price',precision:2,minMove:.01}});
  const volume=chart.addSeries(HistogramSeries,{priceFormat:{type:'volume'},priceScaleId:'',priceLineVisible:false,lastValueVisible:false});volume.priceScale().applyOptions({scaleMargins:{top:.84,bottom:0}});
  const lines=[p.ma20,p.ma60].map(color=>chart.addSeries(LineSeries,{color,lineWidth:1,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false}));
  plugin.current=createSeriesMarkers(candles,[],{autoScale:true});prices.current=[];linkSeries.current=null;old.current=[];fitted.current=false;
  chart.subscribeCrosshairMove(p=>hover.current?.(typeof p.time==='number'?p.time:null));const state={chart,candles,volume,averages:lines,active:true};setRuntime(state);
  return()=>{state.active=false;setRuntime(null);plugin.current=null;chart.remove();};
 },[light]);
 useEffect(()=>{if(!runtime||runtime.active===false)return;const {chart,candles,volume}=runtime,p=chartTheme(light),range=chart.timeScale().getVisibleLogicalRange(),previous=old.current;
  candles.setData(bars.map(b=>({...b,time:b.time as UTCTimestamp})));volume!.setData(bars.filter(b=>b.volume!==undefined).map(b=>({time:b.time as UTCTimestamp,value:b.volume!,color:b.close>=b.open?p.volumeUp:p.volumeDown})));
  runtime.averages!.forEach((line,j)=>{const period=j?60:20;line.setData(bars.flatMap((b,i)=>i<period-1?[]:[{time:b.time as UTCTimestamp,value:bars.slice(i-period+1,i+1).reduce((s,b)=>s+b.close,0)/period}]));});
  candles.priceScale().applyOptions({scaleMargins:{top:annotation?.24:.08,bottom:showVolume?.22:.08}});
  if(!fitted.current&&bars.length){chart.timeScale().setVisibleLogicalRange(logicalRange??{from:0,to:bars.length+paddingBars});fitted.current=true;}
  else if(range&&previous.length){const shift=bars.findIndex(b=>b.time===previous[0].time);if(shift>=0)chart.timeScale().setVisibleLogicalRange({from:range.from+shift,to:range.to+shift});else{const removed=previous.findIndex(b=>b.time===bars[0]?.time);chart.timeScale().setVisibleLogicalRange(removed>=0?{from:range.from-removed,to:range.to-removed}:range);}}
  old.current=bars;
 },[runtime,bars,light,averages,showVolume,!!annotation]);
 useEffect(()=>{if(!runtime||runtime.active===false)return;plugin.current?.setMarkers(markers.map(m=>displayMarker(m,focusIds)));for(const line of prices.current)runtime.candles.removePriceLine(line);prices.current=[];
  for(const m of markers.filter(m=>m.price&&(focusIds.includes(m.id??'')||pinnedToPrice(m))))prices.current.push(runtime.candles.createPriceLine({price:Number(m.price),color:m.color,lineWidth:1,lineStyle:2,axisLabelVisible:true,title:m.action==='CLOSE'?'出場':'進場'}));
 },[runtime,markers,focusIds]);
 // Entry-to-exit dashed link, coloured by the trade result; only when both bars are plotted.
 useEffect(()=>{if(!runtime||runtime.active===false)return;const times=new Set(bars.map(b=>b.time));
  const wanted=link&&times.has(link.from.time)&&times.has(link.to.time)&&link.to.time>link.from.time&&[link.from.price,link.to.price].every(Number.isFinite)?link:null;
  if(!wanted){if(linkSeries.current){runtime.chart.removeSeries(linkSeries.current);linkSeries.current=null;}return;}
  if(!linkSeries.current)linkSeries.current=runtime.chart.addSeries(LineSeries,{lineWidth:2,lineStyle:2,priceLineVisible:false,lastValueVisible:false,crosshairMarkerVisible:false,pointMarkersVisible:false});
  linkSeries.current.applyOptions({color:wanted.color});
  linkSeries.current.setData([{time:wanted.from.time as UTCTimestamp,value:wanted.from.price},{time:wanted.to.time as UTCTimestamp,value:wanted.to.price}]);
 },[runtime,bars,link?.from.time,link?.from.price,link?.to.time,link?.to.price,link?.color]);
 useEffect(()=>{if(!runtime||runtime.active===false||!bars.length)return;runtime.chart.timeScale().setVisibleLogicalRange(logicalRange??{from:0,to:bars.length+paddingBars});},[runtime,logicalRange?.from,logicalRange?.to,resetToken]);
 useEffect(()=>{if(!runtime||runtime.active===false||!onHistoryEdge)return;const scale=runtime.chart.timeScale(),element=runtime.chart.chartElement();let gestureUntil=0;const arm=()=>{gestureUntil=performance.now()+1800;};const changed=(r:{from:number;to:number}|null)=>{if(!r||performance.now()>gestureUntil)return;if(r.from< -8)historyEdge.current?.('before');else if(r.to>bars.length+24)historyEdge.current?.('after');};element.addEventListener('pointerdown',arm);element.addEventListener('wheel',arm,{passive:true});scale.subscribeVisibleLogicalRangeChange(changed);return()=>{element.removeEventListener('pointerdown',arm);element.removeEventListener('wheel',arm);if(runtime.active!==false)scale.unsubscribeVisibleLogicalRangeChange(changed);};},[runtime,bars.length,!!onHistoryEdge]);
 useEffect(()=>{if(!runtime||runtime.active===false||!timeZone)return;runtime.chart.applyOptions({localization:{timeFormatter:(t:Time)=>typeof t==='number'?historyDateInput(t,timeZone).replace('T',' '):String(t)},timeScale:{lockVisibleTimeRangeOnResize:true,tickMarkFormatter:(t:Time,kind:number)=>typeof t==='number'?(kind>=3?historyDateInput(t,timeZone).slice(11):historyDateInput(t,timeZone).slice(0,10)):String(t)}});},[runtime,timeZone]);
 const drawingScope=scope??`${ariaLabel}:${bars[0]?.time??''}:${bars.at(-1)?.time??''}`;
 return <div className="chart-frame gd-chart-workspace" data-annotated={!!annotation||undefined} style={{height:'100%',minHeight:280}}><ChartWorkspaceTools runtime={runtime} bars={bars} scope={drawingScope} defaultVolume={showVolume} defaultAverages={averages}/><div className="gd-chart-plot"><div ref={host} className="chart-canvas" role="img" aria-label={ariaLabel}/>{annotation&&<div className="chart-annotation" role="note" aria-label="歷史原單報酬">{annotation}</div>}{hoverLabel&&<output className="trade-hover-label">{hoverLabel}</output>}</div></div>;
}
