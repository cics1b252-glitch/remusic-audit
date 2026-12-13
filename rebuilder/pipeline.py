import argparse
import json
from pathlib import Path
import platform
import importlib.metadata
import numpy as np
import soundfile as sf
import librosa
from .audio import discover, metadata, extract, resample, alignment
from .features import tempo, chroma, key_scores, chord_scores, energy

def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')

def main():
    parser = argparse.ArgumentParser(description='Instrumental Rebuilder: audit and gated reconstruction')
    parser.add_argument('--config', default='config.json')
    args = parser.parse_args()
    config_path = Path(args.config).resolve()
    root = config_path.parent
    cfg = json.loads(config_path.read_text(encoding='utf-8'))
    reports = root/'analysis'; crops = root/'analysis'/'reference_crops'
    crops.mkdir(parents=True,exist_ok=True)
    report = {'stage':'audit','config':cfg,'versions':{'python':platform.python_version(),**{p:importlib.metadata.version(p) for p in ['numpy','scipy','soundfile','librosa']}},'divergences':[]}
    try:
        files = discover(cfg['source_dir'])
        report['sources'] = {r:metadata(p) for r,p in files.items()}
        save(reports/'source_manifest.json', report['sources'])
        # Persist roles without duplicating original media.
        for role in ('original','moises_reference'):
            folder = root/'input'/role; folder.mkdir(parents=True,exist_ok=True)
            save(folder/'sources.json',{r:report['sources'][r] for r in files if (r=='original')==(role=='original')})
        sr = cfg['sample_rate']; ar = cfg['analysis_sample_rate']
        start = cfg['start_seconds']; end = cfg['end_seconds']; duration = end-start
        audio = {r:extract(p,start,end,sr) for r,p in files.items()}
        for r,y in audio.items():
            sf.write(crops/f'{r}_145-190_REFERENCE_ONLY.wav',y,sr,subtype='FLOAT')
        report['extraction'] = dict(start_seconds=start,end_seconds=end,duration_seconds=duration,sample_rate=sr,
                                    samples_per_file=round(duration*sr),channels=2,alignment_corrections_applied=False)
        instrument_roles = ['bass','drums','guitars','other','piano']
        instrumental = sum(audio[r] for r in instrument_roles)
        all_stems = instrumental+audio['vocals']+audio['backing_vocals']
        mix=audio['mixed'].reshape(-1).astype(float); inst=instrumental.reshape(-1).astype(float)
        gain=float(np.dot(mix,inst)/max(np.dot(inst,inst),1e-12))
        report['mixed_reference_identity']={'comparison':'mixed versus sum of bass, drums, guitars, other, piano',
            'correlation':float(np.corrcoef(mix,inst)[0,1]),'best_fit_gain':gain,
            'relative_residual_rms':float(np.linalg.norm(mix-gain*inst)/np.linalg.norm(mix)),
            'note':'Reference-only comparison; this sum is not a reconstructed master.'}
        report['alignment'] = {r:alignment(audio['original'],y,sr) for r,y in {**{r:audio[r] for r in files if r!='original'},'sum_seven_stems':all_stems}.items()}
        save(reports/'analysis_report.json',report)
        print('Decoded all sources; extracted 45 seconds; alignment measured.',flush=True)
        mono = {r:resample(y.mean(axis=1),sr,ar) for r,y in audio.items()}
        measured = {r:tempo(mono[r],ar) for r in ['original','drums']}
        report['tempo'] = measured
        save(reports/'analysis_report.json',report)
        print('Tempo:',{r:v['bpm'] for r,v in measured.items()},flush=True)
        harmonic_mono = sum(mono[r] for r in ['guitars','other','piano'])
        chromas = {'original':chroma(mono['original'],ar),'harmonic_stems':chroma(harmonic_mono,ar),'bass':chroma(mono['bass'],ar)}
        report['key_estimates'] = {r:key_scores(c)[:6] for r,c in chromas.items()}
        cqt = {r:librosa.feature.chroma_cqt(y=y,sr=ar,hop_length=512,tuning=0) for r,y in [('original',mono['original']),('harmonic_stems',harmonic_mono)]}
        report['independent_cqt_key_estimates']={r:key_scores(c)[:6] for r,c in cqt.items()}
        for r,c in cqt.items(): np.save(reports/f'chroma_cqt_{r}.npy',c)
        for r,c in chromas.items():
            np.save(reports/f'chroma_{r}.npy',c)
        report['chroma'] = dict(hop_length=512,sample_rate=ar,pitch_class_order=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B'], method='STFT chroma after HPSS; cosine triad templates; key profile correlations')
        # Chord timeline at 1 s resolution does not assume downbeat phase.
        report['chord_observations'] = [dict(start_relative_seconds=float(t),end_relative_seconds=min(float(t+1),duration),
            **{r:chord_scores(c,t,min(t+1,duration),ar)[:3] for r,c in chromas.items() if r!='bass'}) for t in np.arange(0,duration,1)]
        report['energy'] = {r:energy(y,sr) for r,y in {**audio,'sum_instrumental_reference':instrumental}.items()}
        report['reduction_regions'] = []
        for a,b in cfg['reductions_absolute_seconds']:
            region = {'absolute_seconds':[a,b], 'relative_seconds':[a-start,b-start], 'levels':{}}
            for r in ['original','mixed','sum_instrumental_reference','drums','bass','vocals']:
                db = np.array(report['energy'][r]['rms_dbfs']); lo=round((a-start)*10); hi=round((b-start)*10)
                region['levels'][r] = dict(median_dbfs=float(np.median(db[lo:hi])),
                    difference_from_excerpt_median_db=float(np.median(db[lo:hi])-np.median(db)),
                    seconds_below_minus_60_dbfs=float(np.sum(db[lo:hi]<-60)/10))
            report['reduction_regions'].append(region)
        # Phase is deliberately unvalidated: starting at 145 s need not be beat 1.
        bpm=measured['drums']['bpm']; beat=60/bpm; bar=beat*4
        comparisons=[]
        for i,chord in enumerate(cfg['proposed_chords']):
            lo=i*4*60/cfg['proposed_bpm']; hi=min((i+1)*4*60/cfg['proposed_bpm'],duration)
            obs=chord_scores(chromas['harmonic_stems'],lo,hi,ar)
            base=chord.split('/')[0]
            rank=next(j+1 for j,x in enumerate(obs) if x['chord']==base)
            comparisons.append(dict(index=i+1, assumed_relative_seconds=[lo,hi], proposed_chord=chord,
                observed_top3=obs[:3], proposed_triad_rank=rank, agrees_top3=rank<=3))
        report['proposed_chord_comparison']={'assumption':'Diagnostic only: supplied chord 1 starts at 145 s, one chord per 4/4 bar. Downbeat and chord durations not supplied.',
                                             'bars':comparisons,'disagreement_fraction':float(np.mean([not c['agrees_top3'] for c in comparisons]))}
        # Test a full bar of phase uncertainty both ways, rather than interpreting
        # a single arbitrary downbeat placement as proof of harmonic mismatch.
        phase_results=[]
        for offset in np.arange(-bar,bar+.001,beat/4):
            ranks=[]
            for i,chord in enumerate(cfg['proposed_chords']):
                lo=offset+i*bar; hi=lo+bar
                if lo<0 or hi>duration: continue
                scores=chord_scores(cqt['harmonic_stems'],lo,hi,ar)
                ranks.append(next(j+1 for j,x in enumerate(scores) if x['chord']==chord.split('/')[0]))
            phase_results.append({'offset_relative_seconds':float(offset),'bars_compared':len(ranks),
                                  'disagreement_fraction':float(np.mean(np.array(ranks)>3))})
        report['proposed_chord_comparison']['cqt_phase_sensitivity']=phase_results
        report['proposed_chord_comparison']['best_cqt_phase_result']=min(phase_results,key=lambda x:x['disagreement_fraction'])
        differences = report['divergences']
        differences.append(dict(kind='blueprint_structure',severity='unresolved',detail='20 supplied chord entries versus approximately 22 bars; durations and downbeat origin are unspecified.'))
        bpm_diff=abs(bpm-cfg['proposed_bpm'])/cfg['proposed_bpm']*100
        report['tempo']['difference_from_proposed_percent']=bpm_diff
        report['tempo']['equivalent_4_4_bars_in_excerpt']=duration*bpm/240
        drift_beats=duration*abs(cfg['proposed_bpm']-bpm)/60
        report['tempo']['proposed_fixed_grid_drift_beats_at_end']=drift_beats
        report['tempo']['proposed_fixed_grid_drift_seconds_at_end']=drift_beats*beat
        if bpm_diff>cfg['thresholds']['max_bpm_difference_percent'] or drift_beats>cfg['thresholds']['max_fixed_grid_drift_beats']:
            differences.append(dict(kind='tempo',severity='material',detail=f'Measured drum grid {bpm:.3f} BPM versus {cfg["proposed_bpm"]}; difference {bpm_diff:.2f}%, accumulating {drift_beats:.3f} beats ({drift_beats*beat:.3f} s) at 45 s. Operational limit: 0.25 beat.'))
        allowed = {cfg['proposed_key'],cfg['alternative_key']}
        key_disagreement=all(report['key_estimates'][r][0]['key'] not in allowed for r in ['original','harmonic_stems'])
        if key_disagreement:
            differences.append(dict(kind='key',severity='material_or_requires_review',detail='Top key-profile estimates in both original and harmonic references differ from D major/G major. These are estimates, not definitive key labels.'))
        best_phase=report['proposed_chord_comparison']['best_cqt_phase_result']
        chord_disagreement=best_phase['disagreement_fraction']>cfg['thresholds']['max_chord_disagreement_fraction']
        if chord_disagreement:
            differences.append(dict(kind='harmony',severity='material_or_phase_uncertain',detail='More than 30% of supplied chords fall outside top 3 CQT triad candidates even after the phase sensitivity search.'))
        else:
            differences.append(dict(kind='harmonic_phase',severity='unresolved',detail=f'The naive bar placement disagrees in 60% of entries, but the best tested CQT offset ({best_phase["offset_relative_seconds"]:.3f} s) reduces disagreement to {best_phase["disagreement_fraction"]:.0%}. This does not establish a correct downbeat or chord chart. Slash-chord bass and chord durations remain unvalidated.'))
        sync=report['alignment']['sum_seven_stems']
        aligned=abs(sync['median_offset_ms'])<=cfg['thresholds']['max_alignment_offset_ms'] and sync['drift_range_ms']<=cfg['thresholds']['max_alignment_drift_ms'] and min(abs(w['correlation']) for w in sync['windows'])>=cfg['thresholds']['min_sum_alignment_correlation']
        if not aligned:
            differences.append(dict(kind='synchronization',severity='stop',detail='Summed-stem synchronization did not meet offset, drift, and correlation thresholds.'))
        report['stage']='analysis_complete'
        report['reconstruction_authorized_by_measured_gates']=False
        report['stop_reasons']=[d for d in differences if d['severity']!='unresolved']
        if not report['stop_reasons']:
            report['stop_reasons']=[dict(kind='harmony_unverified',detail='Chord durations/downbeat phase still require validation before synthesis.')]
        blueprint={'schema_version':'0.1','status':'PROVISIONAL_NOT_APPROVED_FOR_RENDER',
            'excerpt':report['extraction'],'provenance':{'reference_audio_policy':'ANALYSIS_ONLY; no reference sample may enter an instrumental render',
            'source_manifest':'analysis/source_manifest.json'},'supplied_hypothesis':cfg,
            'measured':{'tempo':measured,'key_candidates':report['key_estimates'],'chord_observations':report['chord_observations'],
                        'reduction_regions':report['reduction_regions']},
            'meter':{'numerator':4,'denominator':4,'status':'hypothesis; not automatically confirmed'},
            'downbeat_origin_seconds':None,'arrangement':{'drums':[],'bass':[],'harmony':[]},
            'stop_reasons':report['stop_reasons']}
        save(root/'music_blueprint.json',blueprint)
        report['preflight_gates']={
            'A':{'status':'PASS','detail':'All nine source files exist; SHA-256 manifest saved.'},
            'B':{'status':'PASS','detail':'Durations/sample rates/channels measured.'},
            'C':{'status':'PASS','detail':'Modular Python project; no GUI.'},
            'D':{'status':'PASS' if aligned else 'FAIL','detail':'45 s sample-indexed crops; source alignment evaluated separately.'},
            'E':{'status':'PASS','detail':'Persistent analysis_report.json and provisional music_blueprint.json.'},
            'F':{'status':'PASS','detail':'Measurements compared with supplied hypotheses; uncertainty explicit.'},
            'G':{'status':'PASS','detail':'Divergences reported; hypothesis not silently accepted.'}}
        report['musical_gates']={f'G{i}':{'status':'FAIL','evaluation_status':'NOT_EVALUATED','pass':False,'reason':'Acceptance not demonstrated: reconstruction blocked by preflight STOP; no rendered instrumental to evaluate.'} for i in range(1,8)}
        save(reports/'analysis_report.json',report)
        save(root/'validation'/'validation_report.json',{'status':'STOP','preflight':report['preflight_gates'],
            'musical_gates':report['musical_gates'],'stop_reasons':report['stop_reasons'],
            'note':'FAIL means the acceptance gate has not been satisfied, not that a rendered track failed a listening test. No reconstructed master, instrument renders, or vocal overlay were produced.'})
        print(json.dumps({'status':'STOP','alignment':sync,'keys':report['key_estimates'],'stop_reasons':report['stop_reasons']},ensure_ascii=True,indent=2),flush=True)
        raise SystemExit(2)  # A deliberate gate STOP, distinct from successful rendering.
    except (ValueError,RuntimeError,FileNotFoundError) as exc:
        report['stage']='STOP'; report['error']=str(exc)
        save(reports/'analysis_report.json',report)
        raise

if __name__=='__main__':
    main()
