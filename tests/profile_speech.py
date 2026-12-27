"""Run with python -m tests.profile_speech output_name. Uses only synthetic audio."""
import sys
import time
from collections import Counter
from html import escape
from pathlib import Path
from engine.speech import Interpreter

CASES = [('en','ml','I will call you tomorrow.'), ('en','hi','Have you eaten breakfast?'),
         ('hi','en','आप कैसे हैं?'), ('ml','en','ഞാൻ നാളെ വിളിക്കാം.'),
         ('hi','en','खाना खा लिया?'), ('hi','en','अभी नहीं।'),
         ('hi','en','मैं कल घर आऊँगा।'), ('en','ml','When are you coming home?')]

def profile(engine, clips):
    durations = Counter()
    elapsed = []
    stack = []
    def trace(frame, event, arg):
        if event not in ('call','return'):
            return
        name = frame.f_code.co_name
        if name not in {'process','recognize','translate','speak','wrong_microphone','detect_language',
                        'transcribe','decode','_main_loop','_get_audio_features','log_mel_spectrogram','encode_audio','run'}:
            return
        if event == 'call':
            stack.append((name,time.perf_counter()))
        else:
            key = tuple(n for n,_ in stack)
            durations[key] += time.perf_counter()-stack.pop()[1]
    for i in range(3):
        for (src,dst,text),clip in zip(CASES,clips):
            if i == 2:
                sys.setprofile(trace)
            try:
                result = engine.process(clip,src,dst)
            finally:
                sys.setprofile(None)
            if i < 2:
                elapsed.append(result.elapsed)
                print(src,dst,round(result.elapsed*1000),text,result.heard,'→',result.translated,flush=True)
    print(f"Mean over {len(elapsed)} unprofiled phrases: {1000*sum(elapsed)/len(elapsed):.1f} ms")
    return durations

def flame(times):
    width = 1100
    height = 28*max(map(len,times))
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">']
    def draw(key,x):
        w = times[key]*width/times['process',]
        y = height-28*len(key)
        label = escape(f'{key[-1]} {times[key]*1000:.0f} ms')
        color = ['#ffbb52','#ff8159','#fa6454','#ef4444','#ff9261'][len(key)%5]
        svg.append(f'<g><title>{label}</title><rect x="{x}" y="{y}" width="{w}" height="27" fill="{color}" stroke="white"/>')
        if len(label) > w/7.5-1:
            label = key[-1] if len(key[-1]) < w/7.5-1 else ""
        svg.append(f'<text x="{x+3}" y="{y+18}" font-family="monospace" font-size="12">{label[:max(0,int(w/7.5)-1)]}</text></g>')
        for child in times:
            if child[:-1] == key:
                x += draw(child,x)
        return w
    draw(('process',),0)
    return ''.join(svg)+'</svg>'

if __name__ == '__main__':
    engine = Interpreter()
    engine.warmup()
    clips = [engine.sample(text,src) for src,_,text in CASES]
    times = profile(engine,clips)
    print(times)
    Path(sys.argv[1]+'.svg').write_text(flame(times))
