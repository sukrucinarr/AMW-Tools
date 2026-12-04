"""Game-side CPU logic: ball layouts, ball states, shot decisions and walking routes (numpy, table frame unless noted).

A decision is the planner's best pot the striker can play from one of its stations. Without one, the fallbacks in
order (with legal shots on): a legal position shot leaving a pot, a nudge, the other legal shots, a reposition (a
cue-ball-only roll), a pinch (a reposition into a near cushion) and a push into a ball the cue ball rests on. A pot that re-scores under defer_p
gives way to a legal shot (or a reposition) leaving a pot, at most defer_max times in a row.
"""
import numpy as np

from poolbot import navigation as nav_
from poolbot.game import planner as pl

ON, POTTED, OFF = 0, 1, 2
KINDS = ('pot', 'reposition', 'nudge', 'push', 'legal')
FIXED_SPEED = ('reposition', 'legal')       # kinds played at their own speed index vi
_EMPTY = dict(obj=np.zeros(0, int), pose=np.zeros((0, 3)), ball_b=np.zeros((0, 2)), rel=np.zeros(0))


def game_layouts(planner, n, seed, first=0):
    """(n, 9, 2) ball spots of games first .. first + n - 1, ball 0 the cue ball; game g from default_rng([seed, g])."""
    return np.stack([planner.random_layout(np.random.default_rng([seed, g])) for g in range(first, first + n)])


def classify(planner, pos_env, drop_m, tray_margin_m):
    """Ball states (...,) ON / POTTED / OFF and pocket index (...,) (-1 unless POTTED) of env-frame centres (..., 3):
    below surface_z - drop_m a ball is POTTED if a cutout grown by tray_margin_m holds it, else OFF."""
    pos_env = np.asarray(pos_env, float)
    xy = nav_.to_table(planner.table, pos_env[..., :2])
    below = pos_env[..., 2] < float(planner.table['surface_z']) - drop_m
    cut = planner.cut
    inside = ((xy[..., None, 0] >= cut[:, 0] - tray_margin_m) & (xy[..., None, 0] <= cut[:, 1] + tray_margin_m)
              & (xy[..., None, 1] >= cut[:, 2] - tray_margin_m) & (xy[..., None, 1] <= cut[:, 3] + tray_margin_m))
    pocket = np.where(inside.any(-1), inside.argmax(-1), -1)
    state = np.where(~below, ON, np.where(pocket >= 0, POTTED, OFF))
    return state, np.where(state == POTTED, pocket, -1)


def ban_key(kind, obj, pocket):
    return (str(kind), int(obj), int(pocket))


def _expand(planner, cfg, cue, shots, k):
    """One row per (shot, passing station option) of shots (dict of (n, ...) arrays, psi the table-frame launch yaw),
    ordered by shot, then preference; a shot without an option keeps its own station when it has one."""
    n = len(shots['psi'])
    so = planner.station_options(np.broadcast_to(cue, (n, 2)), shots['psi'], cfg['c_min'], k)
    none = ~so['ok'][:, 0]
    if 'pose' in shots and none.any():
        so['pose'][none, 0], so['ball_b'][none, 0], so['rel'][none, 0] = (np.asarray(shots[x])[none] for x in ('pose', 'ball_b', 'rel'))
        so['ok'][none, 0] = np.isfinite(so['pose'][none, 0]).all(-1)
    s, o = np.nonzero(so['ok'])
    rows = {key: np.asarray(v)[s] for key, v in shots.items() if key not in ('pose', 'ball_b', 'rel', 'side', 'yaw_offset')}
    rows.update(pose=so['pose'][s, o], ball_b=so['ball_b'][s, o], rel=so['rel'][s, o], shot=s, option=o)
    return rows


def _first_per_shot(rows, ok):
    """Row index of each shot's first row with ok, in shot order."""
    idx = np.nonzero(ok)[0]
    return idx[np.unique(rows['shot'][idx], return_index=True)[1]]


def decide(planner, cfg, jobs, rngs, check=None):
    """One decision per job (dict cue (2,), objs (8, 2), alive (8,); optional ban, a set of ban_key, and deferrals, the
    low pots deferred in a row before it), drawing from rngs (one Generator per job).

    check, if given, maps one candidate dict per job (obj (n,), pose (n, 3) env-frame station, ball_b (n, 2), rel (n,))
    to one (n, len(speeds_mps)) bool array per job: whether the striker can play each row at each speed. It is called
    for the pots and again for the fallbacks when needed.

    Returns dicts: kind ('pot', 'reposition', 'nudge', 'push', 'legal' or 'stuck'); for a shot also obj, pocket, psi
    (env-frame launch yaw), speed, station (3,) env-frame pelvis pose, ball_b, rel, ban and the scores; plus candidate
    counts, the infeasible pairs' first failing reasons, and the defer / fallback counts when consulted."""
    P = planner.P
    nv = len(P['speeds_mps'])
    V = np.asarray(P['speeds_mps'], float)
    slow = V <= float(P['pinch_mps']) + 1e-9 if P.get('pinch_mps') else np.zeros(nv, bool)    # pinch-only speeds
    direct_v = V <= float(P['direct_max_mps']) + 1e-9 if P.get('direct_max_mps') else np.ones(nv, bool)
    bank_v = V >= float(P.get('bank_min_mps') or 0.) - 1e-9
    pot_key = lambda o, pk, rl: ban_key('pot', o, pk) if rl < 0 else ban_key('bank', o, 4 * pk + rl)
    k_opt = int(P['station_options'])
    pend = []
    for job in jobs:
        cue, objs, alive = (np.asarray(job[k], float if k != 'alive' else bool) for k in ('cue', 'objs', 'alive'))
        cands, reasons = planner.candidates(cfg, cue, objs, alive)
        row = dict(kind='pot', n_feasible=int(len(cands['obj'])),
                   reasons={pl.REASONS[k - 1]: int(reasons[k]) for k in range(1, len(pl.REASONS) + 1)}, n_banned=0,
                   n_striker=None)
        ban = job.get('ban') or set()
        if ban and len(cands['obj']):
            keep = np.array([pot_key(o, p, rl) not in ban for o, p, rl in zip(cands['obj'], cands['pocket'], cands['rail'])],
                            bool)
            row['n_banned'] = int((~keep).sum())
            cands = {k: v[keep] for k, v in cands.items()}
        rows = _expand(planner, cfg, cue, cands, k_opt)
        row['n_options'] = int(len(rows['obj']))
        pend.append([job, cue, objs, alive, rows, row, ban])
    oks = check([x[4] for x in pend]) if check is not None else [np.ones((len(x[4]['obj']), nv), bool) for x in pend]
    for x, ok in zip(pend, oks):
        rows, row = x[4], x[5]
        ok = np.asarray(ok, bool).reshape(len(rows['obj']), nv) & ~slow[None]
        ok = ok & np.where((rows['rail'] < 0)[:, None], direct_v[None], bank_v[None])
        pick = _first_per_shot(rows, ok.any(1))
        x[4] = {k: v[pick] for k, v in rows.items()}
        x[4]['speed_ok'] = ok[pick]
        if check is not None:
            row['n_striker'] = int(len(pick))
    # the playable pots, scored by Monte Carlo at every speed the striker can play them
    choice = {}
    mc = [i for i, x in enumerate(pend) if len(x[4]['obj'])]
    for i in mc:
        t = pend[i][4]
        sel = np.concatenate((np.nonzero(t['rail'] < 0)[0][:P['mc_top']],
                              np.nonzero(t['rail'] >= 0)[0][:int(P.get('bank_top') or 0)]))
        pend[i][4] = {k: v[sel] for k, v in t.items()}
    if mc:
        mc_jobs = [dict(cue=pend[i][1], objs=pend[i][2], alive=pend[i][3], target=pend[i][4]['obj'], dir=pend[i][4]['dir'],
                        analytic=pend[i][4]['analytic'], speed_ok=pend[i][4]['speed_ok'],
                        bias=np.where(pend[i][4]['rail'] >= 0, -float(P.get('bank_margin') or 0.), 0.)) for i in mc]
        choice = dict(zip(mc, planner.mc_choose(cfg, mc_jobs, [rngs[i] for i in mc])))
    # fallbacks: every kind without a playable pot; a low pot consults only the shots that leave a pot
    fb, deferring = {}, set()
    for i, (job, cue, objs, alive, cands, row, ban) in enumerate(pend):
        low = (i in choice and choice[i]['p_rescore'] < P['defer_p']
               and int(job.get('deferrals', 0)) < int(P['defer_max']))
        if len(cands['obj']) and not low:
            continue
        k_rep = int(P['repos_options'])
        reps = planner.reposition_options(cfg, cue, objs, alive, k_rep + len(ban)) if P['reposition'] else []
        reps = [r for r in reps if ban_key('reposition', r['di'], r['vi']) not in ban]
        pinch = [r for r in reps if r['pinch']][:k_rep]
        reps = [r for r in reps if not r['pinch']][:k_rep]
        legs = []
        if P.get('legal'):
            legs = planner.legal_options(cfg, cue, objs, alive, int(P['legal_options']) + len(ban), rng=rngs[i])
            legs = [x for x in legs if ban_key('legal', x['key'], -1) not in ban][:int(P['legal_options'])]
        if low and P.get('legal'):
            items = [('legal', x) for x in legs if x['score'] >= max(float(P['defer_spot_min']), 0.)]
            row['defer'] = dict(p_rescore=float(choice[i]['p_rescore']), deferrals=int(job.get('deferrals', 0)),
                                legal_with_pot=len(items), reposition_with_pot=0)
            deferring.add(i)
        elif low:
            items = [('reposition', r) for r in reps if r['score'] >= max(float(P['defer_spot_min']), 0.)]
            row['defer'] = dict(p_rescore=float(choice[i]['p_rescore']), deferrals=int(job.get('deferrals', 0)),
                                reposition_with_pot=len(items))
            deferring.add(i)
        else:
            nuds = planner.nudge_options(cfg, objs, alive, cue[None], int(P['nudge_options']) + len(ban)) if P['nudge'] else []
            nuds = [x for x in nuds if ban_key('nudge', x[1], -1) not in ban][:int(P['nudge_options'])]
            pushes = planner.push_options(cfg, cue, objs, alive, int(P['push_options']) + len(ban))
            pushes = [x for x in pushes if ban_key('push', x[3], -1) not in ban][:int(P['push_options'])]
            if P.get('legal'):
                items = ([('legal', x) for x in legs if x['score'] >= 0] + [('nudge', x) for x in nuds]
                         + [('legal', x) for x in legs if x['score'] < 0] + [('reposition', r) for r in reps])
            else:
                items = ([('reposition', r) for r in reps if r['score'] >= 0] + [('nudge', x) for x in nuds]
                         + [('reposition', r) for r in reps if r['score'] < 0])
            pinch_from = len(items)
            items = items + [('reposition', r) for r in pinch] + [('push', x) for x in pushes]
            row['fallback'] = dict(reposition=len(reps), reposition_with_pot=sum(1 for r in reps if r['score'] >= 0),
                                   nudge=len(nuds), pinch=len(pinch), push=len(pushes), legal=len(legs),
                                   legal_with_pot=sum(1 for x in legs if x['score'] >= 0), pinch_from=pinch_from)
        if not items:
            continue
        dirs = np.array([it[1]['dir'] if it[0] in FIXED_SPEED else it[1][2] for it in items], float)
        shots = dict(kind=np.array([KINDS.index(it[0]) for it in items]),
                     obj=np.array([-1 if it[0] == 'reposition' else it[1]['obj'] if it[0] == 'legal' else it[1][1]
                                   for it in items]),
                     dir=dirs, psi=np.arctan2(dirs[:, 1], dirs[:, 0]),
                     vi=np.array([it[1]['vi'] if it[0] in FIXED_SPEED else -1 for it in items]),
                     key=np.array([it[1]['di'] if it[0] == 'reposition' else it[1]['key'] if it[0] == 'legal'
                                   else it[1][3] if it[0] == 'push' else it[1][1] for it in items]),
                     score=np.array([it[1]['score'] if it[0] in FIXED_SPEED else np.nan for it in items]),
                     D_cg=np.array([float(np.hypot(*(it[1]['rest'] - cue))) if it[0] == 'reposition'
                                    else float(np.hypot(*(objs[it[1]['obj']] - cue))) - 2 * planner.R if it[0] == 'legal'
                                    else float(np.hypot(*(objs[it[1][1]] - cue))) - 2 * planner.R for it in items]))
        fb[i] = _expand(planner, cfg, cue, shots, k_opt)
        row['defer' if low else 'fallback']['options'] = int(len(fb[i]['obj']))
    if fb:
        lists = [fb[i] if i in fb else _EMPTY for i in range(len(pend))]
        oks = check(lists) if check is not None else [np.ones((len(c['obj']), nv), bool) for c in lists]
        for i, rows in fb.items():
            ok = np.asarray(oks[i], bool).reshape(len(rows['obj']), nv)
            ok = ok & (np.arange(nv) < len(planner.fallback_speeds()))[None]
            ok = ok & ~(slow[None] & (rows['kind'] != KINDS.index('reposition'))[:, None])
            # a nudge only at the speeds whose cue ball still moves at nudge_arrive_mps when it reaches its ball
            nud = rows['kind'] == KINDS.index('nudge')
            short = nud[:, None] & (pl.leg_speed(V[None], rows['D_cg'][:, None], True, P) < float(P['nudge_arrive_mps']))
            pend[i][5]['defer' if i in deferring else 'fallback']['nudge_short'] = int((ok.any(1) & ~(ok & ~short).any(1)).sum())
            ok = ok & ~short
            rep_ok = ok[np.arange(len(ok)), np.maximum(rows['vi'], 0)]
            fixed = np.isin(rows['kind'], [KINDS.index(x) for x in FIXED_SPEED])
            play = np.where(fixed, rep_ok, ok.any(1))
            pend[i][5]['defer' if i in deferring else 'fallback']['striker_rows'] = int(play.sum())
            j = np.nonzero(play)[0]
            if j.size == 0:
                continue
            j = int(j[0])
            kind = KINDS[int(rows['kind'][j])]
            speed = float(V[rows['vi'][j]]) if kind in FIXED_SPEED else float(V[np.nonzero(ok[j])[0][0]])
            psi = float(rows['psi'][j])
            d = rows['dir'][j]
            if i in deferring:
                ch, top = choice.pop(i), pend[i][4]
                c = ch['best']
                pend[i][5]['deferred'] = dict(obj=int(top['obj'][c]), pocket=int(top['pocket'][c]), speed=float(ch['speed']),
                                              p_select=float(ch['p_select']), p_rescore=float(ch['p_rescore']))
            pend[i][5].update(
                kind=kind, obj=int(rows['obj'][j]), pocket=-1, psi=psi + float(planner.table['yaw']), speed=speed,
                station=rows['pose'][j], ball_b=rows['ball_b'][j], rel=float(rows['rel'][j]), p_select=0., p_rescore=0.,
                analytic=0., cut_deg=0., D_cg=float(rows['D_cg'][j]), D_op=float('nan'),
                e_min=float(planner.min_elevation_deg(pl.exit_distance(pend[i][1], -d, planner.a, planner.b))),
                ban=list(ban_key(kind, int(rows['key'][j]), int(rows['vi'][j]) if kind == 'reposition' else -1)),
                score=float(rows['score'][j]), option=int(rows['option'][j]), fallback_rank=int(rows['shot'][j]))
    out = []
    for i, (job, cue, objs, alive, top, row, ban) in enumerate(pend):
        if i in choice:
            ch = choice[i]
            c = ch['best']
            row.update(obj=int(top['obj'][c]), pocket=int(top['pocket'][c]), psi=float(top['psi'][c]) + float(planner.table['yaw']),
                       speed=float(ch['speed']), station=np.asarray(top['pose'][c], float),
                       ball_b=np.asarray(top['ball_b'][c], float), rel=float(top['rel'][c]), p_select=float(ch['p_select']),
                       p_rescore=float(ch['p_rescore']), analytic=float(top['analytic'][c]), cut_deg=float(top['cut_deg'][c]),
                       D_cg=float(top['D_cg'][c]), D_op=float(top['D_op'][c]), e_min=float(top['e_min'][c]),
                       ban=list(pot_key(int(top['obj'][c]), int(top['pocket'][c]), int(top['rail'][c]))),
                       option=int(top['option'][c]), rail=int(top['rail'][c]))
        elif row['kind'] == 'pot':
            row['kind'] = 'stuck'
        out.append(row)
    return out


def route(planner, start_xy, station):
    """Carrot input (samples (k_max, 3), rem (k_max,), last) and the route record from env-frame start (2,) to station
    (3,). Raises ValueError when navigation has no route."""
    nav = planner.nav
    r = nav_.plan(planner.table, np.asarray(start_xy, float), np.asarray(station, float), nav)
    samples, rem, last = nav_.resample(r['points'], float(station[2]), float(nav['ds_m']), int(nav['k_max']))
    return samples, rem, last, dict(kind=r['kind'], length_m=r['length_m'], escape=bool(r['escape']), corners=r['corners'])
