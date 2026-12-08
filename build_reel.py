# SPDX-License-Identifier: GPL-2.0-only
# Modified 2026-12-08.
"""Build a Facebook-ready MP4 using only the sources included in this directory."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from midi_reader import notes, read
import reel_motion as motion
from vonatkurt import write_train_horn

ROOT = Path(__file__).resolve().parent
WORK = ROOT / 'kimenet'
RATE = 48000
TARGET_LUFS = -14.0
MAX_TRUE_PEAK = -1.6
FIRST_BAR, BARS = 21, 8
BASENAME = 'Pecs-Budapest-Facebook-Reel'
SOURCE_URL = 'https://github.com/animforras/pecsbpbusz'
CREDIT = ('Felhasznált grafika · © 2007–2016 OpenGFX Team (GNU GPL v2). '
          'Felhasznált zene · „Modern Motion”, Kyle Timmerman (OpenMSX, GNU GPL v2). '
          'Átdolgozva 2026-12-08. Forrás · ' + SOURCE_URL)


def score():
    midi=ROOT/'hang/modern_motion.mid'
    division,events,meta=read(midi)
    tempos={int.from_bytes(v,'big') for _,_,kind,v in meta if kind==81}
    assert tempos=={500000}
    tick_samples=RATE*.5/division
    first=(FIRST_BAR-1)*4*division
    end=first+BARS*4*division
    assert (end-first)*tick_samples==motion.SECONDS*RATE
    answer=[]
    for start,stop,*fields in notes(events):
        if first<=start<end:
            assert stop<=end
            answer.append([round((start-first)*tick_samples), round((stop-start)*tick_samples),*fields])
    return answer


def ffmpeg(*args):
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y',*map(str,args)],check=True)


def event_list(folder):
    horn = folder / 'vonatkurt.wav'
    write_train_horn(horn, RATE)
    for stem, source in [('bus', ROOT / 'hang/osfx_25.wav'), ('train', horn)]:
        # Clear bus rumble and bring out the engine on small speakers.
        bus_eq = ['-af', 'highpass=f=65,equalizer=f=1100:t=q:w=0.85:g=2'] if stem == 'bus' else []
        ffmpeg('-i',source,'-map','0:a:0','-ar',RATE,'-ac',1,
               *bus_eq,'-f','f32le',folder/f'{stem}.raw')
    events=[]
    def add(stem,time,pan,gain,length,duck):
        events.append(dict(file=str(folder/f'{stem}.raw'),time=time,pan=pan,gain=gain,length=length,duck=duck))
    # Each departure sounds the modelled two-tone horn.
    add('train',.41,-.35,.43,1.48,.14)
    add('train',motion.SECONDS/2+.41,.16,.39,1.48,.13)
    for bus in range(motion.BUS_COUNT):
        for stop,(departure,*_) in enumerate(motion.LEGS):
            t=(departure+motion.DWELL-motion.BUS_PHASE-bus*motion.SECONDS)%motion.BUS_PERIOD
            if t<motion.SECONDS:
                # The far lane sounds quieter than the nearer lane at the same stop.
                level,length=[(.48,2.85),(.44,2.82),(.29,2.05),(.36,2.45)][stop]
                add('bus',t,(-.38 if stop in (0,3) else .29),level,length,.15)
    return events


def soundtrack():
    with TemporaryDirectory(prefix='audio-',dir=WORK) as tmp:
        folder=Path(tmp)
        raw=folder/'mixed.f32'
        job=dict(rate=RATE,seconds=motion.SECONDS,notes=score(),effects=event_list(folder),output=str(raw))
        subprocess.run(['node',str(ROOT/'gm_render.js')],input=json.dumps(job).encode(),check=True)
        assert raw.stat().st_size==motion.SECONDS*RATE*2*4
        fmt=['-f','f32le','-ar',str(RATE),'-ac','2','-i',str(raw)]
        # A constant mastering gain preserves the circular tails of the music.
        scan=subprocess.run(['ffmpeg','-hide_banner','-nostats',*fmt,'-af',
                f'loudnorm=I={TARGET_LUFS}:TP={MAX_TRUE_PEAK}:LRA=10:print_format=json','-f','null','-'],
                capture_output=True,text=True,check=True)
        metrics=json.loads(re.search(r'\{[^{}]*"input_i"[^{}]*\}',scan.stderr).group())
        change=min(TARGET_LUFS-float(metrics['input_i']),MAX_TRUE_PEAK-float(metrics['input_tp']))
        print(f"Mastering gain {change:+.2f} dB (original {metrics['input_i']} LUFS, {metrics['input_tp']} dBTP)",flush=True)
        ffmpeg(*fmt,'-af',f'volume={change:.4f}dB','-c:a','pcm_s24le',WORK/'mix.wav')


def join():
    ffmpeg('-i',WORK/'video.mp4','-i',WORK/'mix.wav','-map','0:v:0','-map','1:a:0',
           '-map_metadata','-1','-c:v','copy','-c:a','aac','-b:a','224k','-ar',RATE,'-ac','2',
           '-metadata','title=Pécs ↔ Budapest | Új expresszbuszjáratok',
           '-metadata','date=2026-12-08',
           '-metadata','copyright=Teljes film · GNU General Public License v2.0 only (GPL-2.0-only)',
           '-metadata',f'comment={CREDIT}',
           '-metadata:s:a:0','language=und','-movflags','+faststart',WORK/(BASENAME+'.mp4'))


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--audio-only',action='store_true',help='Reuse kimenet/video.mp4')
    args=parser.parse_args()
    WORK.mkdir(exist_ok=True)
    if not args.audio_only:
        from reel_picture import encode
        encode(WORK/'video.mp4')
    soundtrack()
    join()
    ffmpeg('-i', WORK / (BASENAME + '.mp4'), '-an', '-vf',
           r'select=eq(n\,286),crop=1440:1800:0:380', '-frames:v', '1',
           '-update', '1', WORK / (BASENAME + '-allokep.png'))
