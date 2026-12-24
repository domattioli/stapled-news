import subprocess,sys
R='src/stapled/'
M=[
('infer/em.py','p_correct = sens if true_state == 1 else spec','p_correct = spec if true_state == 1 else sens'),
('infer/em.py','sens, spec = 1 - spec, 1 - sens','sens, spec = 1 - sens, 1 - spec'),
('infer/em.py','        p_s0, p_s1 = p_s1, p_s0\n',''),
('infer/em.py','est_bias = run["sens"][o_idx] - run["spec"][o_idx]','est_bias = run["spec"][o_idx] - run["sens"][o_idx]'),
('infer/em.py','            AND c.event_id IS NOT NULL\n',''),
('infer/em.py','is not None else 0.5','is not None else 1.0'),
('infer/online_em.py','(t + 2.0) ** (-0.6)','(t + 2.0) ** (0.6)'),
('infer/online_em.py','float(sens - spec)','float(spec - sens)'),
('infer/online_em.py','0.99 if anchor_true_state else 0.01','0.01 if anchor_true_state else 0.99'),
('infer/online_em.py','["exp_fp"] += p_s0 * cert * w','["exp_fp"] += p_s1 * cert * w'),
('infer/online_em.py','            anchor_true_state = self._get_anchor(event_id)\n\n            posteriors[event_id], log_ev','            anchor_true_state = None\n\n            posteriors[event_id], log_ev'),
('recover/score.py','>= 0.85 and rank_corr','>= 0.85 or rank_corr'),
('infer/align_incremental.py','mean_cosine[e] < threshold','mean_cosine[e] >= threshold'),
]
T='tests/unit/test_em_inference.py tests/unit/test_online_em_recovery.py tests/unit/test_recovery_score.py tests/unit/test_align_incremental.py'.split()
for f,a,b in M:
    s=open(R+f).read(); assert s.count(a)==1,(f,a,s.count(a))
    try:
        open(R+f,'w').write(s.replace(a,b))
        o=subprocess.run([sys.executable,'-m','pytest','-q','-p','no:cacheprovider',*T],capture_output=True,text=True).stdout
    finally: open(R+f,'w').write(s)
    fails=[l.split('::')[1][:60] for l in o.splitlines() if l.startswith('FAILED')]
    print('KILLED ' if fails else 'SURVIVED',f,'|',b.strip()[:60],'|',len(fails),fails[:2],flush=True)
