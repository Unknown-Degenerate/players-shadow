import argparse
import json
import sys


def main(argv=None):
    p=argparse.ArgumentParser(prog='python -m shadow'); sub=p.add_subparsers(dest='command',required=True)
    a=sub.add_parser('audit'); a.add_argument('--sessions',required=True); a.add_argument('--out',required=True)
    e=sub.add_parser('extract'); e.add_argument('--sessions',required=True); e.add_argument('--knowledge'); e.add_argument('--adapter',required=True); e.add_argument('--out',required=True); e.add_argument('--limit',type=int); e.add_argument('--resume',action='store_true')
    g=sub.add_parser('segment'); g.add_argument('--audit',required=True); g.add_argument('--extraction',required=True); g.add_argument('--out',required=True)
    m=sub.add_parser('map-actions'); m.add_argument('--audit',required=True); m.add_argument('--extraction',required=True); m.add_argument('--out',required=True)
    j=sub.add_parser('associate'); j.add_argument('--audit',required=True); j.add_argument('--extraction',required=True); j.add_argument('--out',required=True)
    d=sub.add_parser('split'); d.add_argument('--audit',required=True); d.add_argument('--extraction',required=True); d.add_argument('--out',required=True); d.add_argument('--seed',type=int,default=42)
    d.add_argument('--resume',action='store_true')
    r=sub.add_parser('review'); r.add_argument('--dataset',required=True); r.add_argument('--annotations'); r.add_argument('--out')
    h=sub.add_parser('integrate-review'); h.add_argument('--dataset',required=True); h.add_argument('--annotations',required=True); h.add_argument('--out',required=True)
    q=sub.add_parser('verify-duplicates'); q.add_argument('--dataset',required=True); q.add_argument('--sessions',required=True); q.add_argument('--out',required=True)
    z=sub.add_parser('recover-dataset')
    for name in ('dataset','annotations','duplicates','adapter','out'): z.add_argument('--'+name,required=True)
    rev=sub.add_parser('revise-evaluation')
    for name in ('dataset','recovery','out'): rev.add_argument('--'+name,required=True)
    probe=sub.add_parser('probe-map')
    for name in ('features','adapter'): probe.add_argument('--'+name,required=True)
    gate=sub.add_parser('accept-dataset')
    for name in ('dataset','recovery','review','adapter','features'): gate.add_argument('--'+name,required=True)
    for name in ('evaluation','runtime','wrapper','policy','hierarchy'): gate.add_argument('--'+name)
    for name in ('verify-dataset','baseline'):
        v=sub.add_parser(name); v.add_argument('--dataset',required=True)
    train=sub.add_parser('train',help='Fit a visual movement model from reviewed frames')
    for arg in ('sessions','annotations','out'): train.add_argument('--'+arg, required=True)
    train.add_argument('--reviewer')
    split=train.add_mutually_exclusive_group()
    split.add_argument('--validation-session')
    split.add_argument('--validation-start',type=int)
    predict=sub.add_parser('predict')
    predict.add_argument('--model',required=True)
    predict.add_argument('--frame',required=True)
    play=sub.add_parser('play',help='Observe by default, opt in to bounded X11 movement')
    play.add_argument('--model',required=True)
    play.add_argument('--window',required=True)
    play.add_argument('--steps',type=int,default=20)
    play.add_argument('--interval',type=float,default=.4)
    play.add_argument('--execute',action='store_true')
    play.add_argument('--diagonals',action='store_true')
    play.add_argument('--inventory',help='inventory model; enables inventory handling')
    play.add_argument('--allow-use',action='store_true',help='let inventory handling use items')
    for name in ('evaluate','export'): sub.add_parser(name,help='Not implemented')
    sub.add_parser('probe-adapter', help='Check Shadow movement offline without sending input')
    args=p.parse_args(argv)
    if args.command in ('train','predict','play'):
        import subprocess
        try:
            from . import bot
            if args.command=='train':
                report=bot.fit(args.sessions,args.annotations,args.out,args.reviewer,args.validation_session,args.validation_start)
            elif args.command=='predict':
                with bot.Image.open(args.frame) as im:
                    report=bot.predict(bot.load(args.model),bot.features(im))
            else:
                if not 1<=args.steps<=1000 or not .12<=args.interval<=30:
                    p.error('steps must be 1..1000 and interval 0.12..30 seconds')
                report=bot.play(bot.load(args.model),args.window,args.steps,args.execute,args.diagonals,args.interval,
                    __import__('shadow.inventory').inventory.load(args.inventory) if args.inventory else None,args.allow_use)
        except ImportError as e: print(str(e),file=sys.stderr); return 4
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
            print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command == 'probe-adapter':
        from .probe import probe_adapter
        try:
            print(json.dumps(probe_adapter(), sort_keys=True))
            return 0
        except (ValueError, OSError, SyntaxError, TypeError) as exc:
            print(str(exc), file=sys.stderr)
            return 3
    if args.command in ('segment','map-actions','associate'):
        try:
            from .align import segment_reports
            report=segment_reports(args.audit,args.extraction,args.out,actions=args.command!='segment',associate=args.command=='associate')
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 2
        print(json.dumps(report)); return 0
    if args.command in ('verify-dataset','baseline'):
        try:
            from .dataset import verify_dataset, baseline
            report=baseline(args.dataset) if args.command=='baseline' else {'dataset_id':verify_dataset(args.dataset)[0]['dataset_id'],'verified':True}
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command in ('revise-evaluation','probe-map'):
        try:
            from .dataset import evaluation_revision, probe_map
            report=evaluation_revision(args.dataset,args.recovery,args.out) if args.command=='revise-evaluation' else probe_map(args.features,args.adapter)
        except ImportError as e: print(str(e),file=sys.stderr); return 4
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command=='accept-dataset':
        try:
            from .dataset import acceptance
            report=acceptance(args.dataset,args.recovery,args.review,args.adapter,args.features,args.evaluation,args.runtime,args.wrapper,args.policy,args.hierarchy)
        except (ValueError,OSError,KeyError,TypeError,SyntaxError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0 if report['promotion_ready'] else 3
    if args.command=='recover-dataset':
        try:
            from .dataset import recover
            report=recover(args.dataset,args.annotations,args.duplicates,args.adapter,args.out)
        except (ValueError,OSError,KeyError,TypeError,SyntaxError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command=='verify-duplicates':
        try:
            from .duplicates import verify_frames
            report=verify_frames(args.dataset,args.sessions,args.out)
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command=='integrate-review':
        try:
            from .dataset import reviewed_layer
            report=reviewed_layer(args.dataset,args.annotations,args.out)
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command=='review':
        try:
            from .dataset import review_annotations
            report=review_annotations(args.dataset,args.annotations,args.out)
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 3
        print(json.dumps(report)); return 0
    if args.command=='split':
        try:
            from .dataset import build
            report=build(args.audit,args.extraction,args.out,args.seed,resume=args.resume)
        except (ValueError,OSError,KeyError,TypeError) as e: print(str(e),file=sys.stderr); return 2
        print(json.dumps(report)); return 0
    if args.command=='extract':
        try:
            from .extract import run
            report=run(args.sessions,args.knowledge,args.adapter,args.out,args.limit,**({'resume':True} if args.resume else {}))
        except ImportError as e: print(str(e),file=sys.stderr); return 4
        except (ValueError,OSError) as e: print(str(e),file=sys.stderr); return 2
        print(json.dumps(report)); return 3 if report['errors'] else 0
    if args.command!='audit': print('Not implemented',file=sys.stderr); return 4
    try:
        from .audit import run
        report=run(args.sessions,args.out)
    except ImportError as e: print(str(e),file=sys.stderr); return 4
    except (ValueError,OSError) as e: print(str(e),file=sys.stderr); return 2
    print(json.dumps({'event':'audit_complete','rows':report['rows']})); return 3 if report['validation_failed'] else 0
