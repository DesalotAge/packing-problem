"""Scoped feasible-interpolant correction of the frozen circle LP operator."""
from __future__ import annotations
import json,time
from pathlib import Path
import numpy as np
from . import search
VERSION='lp-backtracking-v1'

def select_interpolant(points,proposal,radii,size,family,deadline,enabled=True):
    chosen=points;chosen_size=size;full_size=None;selected_alpha=0.;tested=[]
    for power in range(13 if enabled else 1):
        if time.process_time()>=deadline:break
        alpha=2.**(-power);raw=points+alpha*(proposal-points)
        repaired=search._feasible(raw,radii,family)
        if repaired is None:continue
        _,ss=repaired
        if power==0:full_size=ss
        tested.append([alpha,ss])
        if ss<chosen_size:chosen,chosen_size,selected_alpha=raw,ss,alpha
    return chosen,chosen_size,{'full_repaired_size':full_size,'selected_alpha':selected_alpha,'selected_repaired_size':chosen_size,'interpolants':tested}

def run_backtracking(instance,seed,cpu_seconds,checkpoint_path,progress_callback=None):
    enabled=bool(instance.get('lp_backtracking_enabled',True));deadline=time.process_time()+cpu_seconds
    old=search._linear_polish;events=[];stats={'calls':0,'full_rejected_shortened_accepted':0,'shortened_best':0,'evaluated_interpolants':0}
    previous={}
    path=Path(checkpoint_path)
    if path.exists():
        state=json.loads(path.read_text())
        if state.get('seed')==seed and state.get('search_method')==VERSION:previous=state.get('backtracking_total',{})
    def corrected(points,radii,size,family,lp_deadline,trust=.05):
        p,ss=old(points,radii,size,family,min(deadline,lp_deadline),trust)
        picked,picked_size,event=select_interpolant(points,p,radii,size,family,min(deadline,lp_deadline),enabled)
        event['before_size']=size;event['lp_raw_size']=ss;event['cpu_remaining']=max(0.,deadline-time.process_time())
        stats['calls']+=1;stats['evaluated_interpolants']+=len(event['interpolants'])
        if 0<event['selected_alpha']<1:stats['shortened_best']+=1
        if event['full_repaired_size'] is not None and event['full_repaired_size']>=size and picked_size<size:stats['full_rejected_shortened_accepted']+=1
        events.append(event)
        # Baseline runs exactly the frozen full-step policy; corrected arm returns
        # the raw selected interpolant so frozen caller performs its usual repair once.
        return (picked,picked_size) if enabled else (p,ss)
    def progress(result):
        result['search_method']=VERSION;result['lp_backtracking_enabled']=enabled
        result['backtracking_diagnostics']=dict(stats);result['backtracking_events']=events[-500:]
        result['backtracking_total']={k:previous.get(k,0)+v for k,v in stats.items()}
        search.atomic_json(path,result)
        if progress_callback:progress_callback(result)
    search._linear_polish=corrected
    try:return search.run_search(instance,seed,max(0.,deadline-time.process_time()),checkpoint_path,progress)
    finally:search._linear_polish=old
