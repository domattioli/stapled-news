import subprocess, sys, pathlib, json, os, re, time
ROOT = pathlib.Path(sys.argv[1])
M = [
# owner, file, old, new, nth(1-based) , test regex
("A","infer/em.py","numerator_sens += p_s1 * cert","numerator_sens += p_s0 * cert",1,"M-step sens uses wrong posterior"),
("A","infer/em.py","p_correct = sens\n    else:\n        p_correct = spec","p_correct = spec\n    else:\n        p_correct = sens",1,"likelihood swaps sens/spec"),
("A","infer/em.py","p_correct = p_correct * cert + (1 - cert) * 0.5","p_correct = p_correct",1,"drop certainty temperature"),
("A","infer/em.py","sens = 1 - spec\n        spec = 1 - sens_copy","sens = 1 - sens\n        spec = 1 - spec",1,"label flip formula wrong"),
("A","infer/em.py","posteriors[event_id] = posteriors[event_id][::-1]","pass",1,"label flip leaves posteriors"),
("A","infer/em.py","est_bias = run[\"sens\"][o_idx] - run[\"spec\"][o_idx]","est_bias = run[\"spec\"][o_idx] - run[\"sens\"][o_idx]",1,"bias sign flip"),
("A","infer/em.py","pi = np.mean([posteriors[e][1] for e in claims_by_event])","pi = np.mean([posteriors[e][0] for e in claims_by_event])",1,"prior from wrong state"),
("A","infer/em.py","AND c.event_id IS NOT NULL\n            ORDER BY","ORDER BY",1,"real run: drop NULL event filter"),
("A","infer/em.py","certainty if certainty else 0.5","certainty if certainty else 1.0",1,"default certainty"),
("A","infer/online_em.py","gamma = (t + 2.0) ** (-0.6)","gamma = (t + 2.0) ** (0.6)",1,"step size sign"),
("A","infer/online_em.py","claim[\"weight\"] = 1.0 / vote_key_counts[vk]","claim[\"weight\"] = 1.0",1,"dedup vote weight dropped"),
("A","infer/online_em.py","\"bias\": float(sens - spec)","\"bias\": float(spec - sens)",1,"online bias sign"),
("A","infer/online_em.py","p_s0, p_s1 = 0.99, 0.01\n                else:\n                    p_s0, p_s1 = 0.01, 0.99","p_s0, p_s1 = 0.01, 0.99\n                else:\n                    p_s0, p_s1 = 0.99, 0.01",2,"anchor clamp flipped (id path)"),
("A","infer/online_em.py","batch_stats[outlet_id][\"exp_fp\"] += p_s0 * cert * w","batch_stats[outlet_id][\"exp_fp\"] += p_s1 * cert * w",1,"exp_fp uses wrong posterior"),
("A","recover/score.py","state_accuracy >= 0.85 and rank_corr >= 0.8","state_accuracy >= 0.85 or rank_corr >= 0.8",1,"verdict and->or"),
("A","recover/score.py","np.mean(true_states == inferred_states)","np.mean(true_states != inferred_states)",1,"accuracy inverted"),
("B","ingest/dedup.py","_hamming_distance(hashes[idx_i], hashes[idx_j]) <= 6","_hamming_distance(hashes[idx_i], hashes[idx_j]) <= 20",1,"simhash threshold loosened"),
("B","ingest/dedup.py","if bit_vector[i] > threshold","if bit_vector[i] < threshold",1,"simhash majority inverted"),
("B","ingest/ncd_dedup.py","cluster_id = base + cluster_idx + 1","cluster_id = cluster_idx + 1",1,"cluster id offset dropped"),
("B","ingest/us_headlines.py","if c >= min_outlet_articles","if c > min_outlet_articles",1,"min outlet articles off by one"),
("B","ingest/us_headlines.py","if ENGLISH_NEGATION.search(title):\n        return \"not-occurred\"","if False:\n        return \"not-occurred\"",1,"negation never detected"),
("B","ingest/stream.py","is_complete = total_size is None or byte_offset >= total_size","is_complete = True",1,"cursor done on partial read"),
("B","ingest/stream.py","if malformed_rate > malformed_threshold","if False",1,"malformed gate removed"),
("B","ingest/stream.py","byte_offset += consumed_bytes\n                        _update_cursor","_update_cursor",1,"mid-stream offset not advanced"),
("B","ingest/fakenewsnet.py","if limit and rows_loaded >= limit","if limit and rows_loaded > limit",2,"limit off by one"),
("B","ingest/csv_loader.py","if not text or len(text) < 200","if not text",1,"short text filter dropped (true.csv)"),
("C","align/cluster.py","if similarity >= similarity_threshold","if similarity <= similarity_threshold",1,"similarity comparison flipped"),
("C","align/cluster.py","if distinct_outlets < min_outlets","if False",1,"min_outlets filter dropped"),
("C","align/embed_align.py","and cosine_sim < 0.75","and cosine_sim < 0.0",1,"disjoint entity guard dropped"),
("C","align/embed_align.py","if len(members) > max_block_size","if len(members) < max_block_size",1,"block cap inverted"),
("C","infer/align_incremental.py","if best_sim >= similarity_threshold","if best_sim < similarity_threshold",1,"incremental join inverted"),
("C","gates.py","if distinct_sources >= 2","if distinct_sources >= 1",1,"corroboration threshold"),
("C","gates.py","COALESCE(a.dedup_cluster_id, a.outlet_id)","a.outlet_id",1,"dedup ignored in corroboration"),
("C","extract/framing.py","certainty = 1.0 - 0.25 * weak_hits - 0.5 * strong_hits","certainty = 1.0 - 0.5 * weak_hits - 0.25 * strong_hits",1,"hedge weights swapped"),
("C","extract/framing.py","(positive_count - negative_count) / (positive_count","(negative_count - positive_count) / (positive_count",1,"valence sign"),
("C","extract/claims.py","if negation and action:","if False:",1,"claim negation dropped"),
("C","synth/generator.py","adjustment = -bias * 0.2","adjustment = bias * 0.2",1,"bias adjustment sign for state 0"),
("C","synth/generator.py","valence + params[\"bias\"] * 0.3","valence - params[\"bias\"] * 0.3",1,"valence bias sign"),
("C","synth/validate.py","passed = p_value >= 0.01","passed = p_value < 0.01",1,"chi2 gate inverted"),
("C","synth/validate.py","or abs(corr) >= 0.1","or abs(corr) < 0.1",1,"bias alignment gate inverted"),
("D","analyze/consensus_distance.py","synd_w = np.array([1.0 / dup_counts[nt] for nt in norm_titles])","synd_w = np.array([1.0 for nt in norm_titles])",1,"syndication weight dropped"),
("D","analyze/consensus_distance.py","dist = 1.0 - sim","dist = sim",1,"distance inverted"),
("D","analyze/consensus_distance.py","axis = R - L","axis = L - R",1,"lean axis sign"),
("D","analyze/consensus_distance.py","gate_pass = rho >= 0.6","gate_pass = True",1,"split-half gate"),
("D","analyze/consensus_distance.py","if len(h1_dists) >= 10 and len(h2_dists) >= 10","if len(h1_dists) >= 1 and len(h2_dists) >= 1",1,"split-half min articles"),
("D","analyze/consensus_distance.py","float(row.get(\"event_outlets\", 1))","1.0",1,"outlet mean coverage weight dropped"),
("D","analyze/consensus_distance.py","> len(outs) / 2","> 0",1,"unrated majority test"),
("D","analyze/consensus_distance.py","LEAN_ORDINAL[c] * weight_by[c]","-LEAN_ORDINAL[c] * weight_by[c]",1,"mean ordinal sign"),
("D","export/explore.py","total - clustered + clusters","total - clustered",1,"dedup collapse arithmetic"),
("D","export/site.py","ORDER BY ror.est_reliability DESC","ORDER BY ror.est_reliability ASC",1,"outlet order"),
("F","baselines.py","ll_s0 *= (1.0 - spec)\n                    ll_s1 *= sens","ll_s0 *= spec\n                    ll_s1 *= sens",1,"batch DS likelihood swap"),
("F","baselines.py","sens = tp / (tp + fn) if (tp + fn) > 0 else 0.5","sens = tn / (tn + fp) if (tn + fp) > 0 else 0.5",1,"majority sens = spec"),
("F","baselines.py","weighted_ones = sum(c[\"certainty\"] for c in claims if c[\"observation\"] == 1)","weighted_ones = sum(c[\"certainty\"] for c in claims if c[\"observation\"] == 0)",1,"weighted majority inverted"),
("F","experiments/e4_external.py","HAVING COUNT(DISTINCT a2.outlet_id) >= ?","HAVING COUNT(DISTINCT a2.outlet_id) > ?",1,"hard claim count off by one"),
("F","experiments/e4_external.py","event_ids = rng.permutation(event_ids).tolist()","pass",1,"seeded event order dropped"),
("F","experiments/e4_external.py","rho_b_fact, _ = spearmanr(boot_rel, boot_fact)","rho_b_fact, _ = spearmanr(boot_rel, boot_bias)",1,"bootstrap CI of fact uses bias"),
("F","experiments/e4_external.py","s[\"n_articles\"] >= min_articles_per_outlet\n            and","True\n            and",1,"min articles filter dropped"),
("F","experiments/e3b_fnn.py","real_shares = np.array([1.0 - s[\"fake_share\"]","real_shares = np.array([s[\"fake_share\"]",1,"rho sign"),
("F","experiments/e3b_fnn.py","s[\"n_labeled_articles\"] >= min_articles_per_outlet and ","",1,"min labeled filter dropped"),
("F","experiments/e3_isot.py","results = [r for r in results if r[\"n_obs\"] >= min_obs]","pass",1,"min_obs filter dropped"),
("F","experiments/e3_isot.py","key=lambda r: r[\"reliability\"], reverse=True)","key=lambda r: r[\"reliability\"], reverse=False)",1,"real rank order"),
("F","experiments/e3_isot.py","inversion_flag = float(mean_rel) < 0.5","inversion_flag = float(mean_rel) > 0.5",1,"inversion flag"),
("F","experiments/e1_recovery.py","np.mean(online_em_dedup_rhos)) >= 0.8","np.mean(online_em_dedup_rhos)) >= 0.0",1,"E1 gate threshold"),
("F","experiments/e1_recovery.py","actual_seed = base_seed + seed_idx","actual_seed = base_seed",1,"E1 inner seed constant"),
("F","experiments/e1_recovery.py","np.percentile(rhos_arr, 2.5)","np.percentile(rhos_arr, 25)",1,"E1 CI percentile"),
("F","experiments/e2_syndication.py","distortion = rho_off_max - rho_on_max","distortion = rho_on_max - rho_off_max",1,"E2 distortion sign"),
("F","experiments/e2_syndication.py","actual_seed = base_seed + seed_idx","actual_seed = base_seed",1,"E2 inner seed constant"),
("F","experiments/e2_syndication.py","wire_outlet_id = min(planted.keys()","wire_outlet_id = max(planted.keys()",1,"E2 wire outlet is best, not worst"),
("F","experiments/e2_syndication.py","for dup_idx in range(multiplicity - 1)","for dup_idx in range(multiplicity)",1,"E2 copies off by one"),
("F","experiments/e5_omission.py","omission_score = 1.0 - coverage_rate","omission_score = coverage_rate",1,"E5 omission sign"),
("F","experiments/e5_omission.py","\"coverage_rate\": cov / denom if denom else 0.0","\"coverage_rate\": cov / (denom + 1) if denom else 0.0",1,"E5 denominator"),
("F","experiments/e5_omission.py","max(votes, key=votes.get)","min(votes, key=votes.get)",1,"E5 majority category"),
("F","experiments/e6_anchoring.py","(e, 1 if e in reuters_events else 0, \"e6_sweep\")","(e, 0 if e in reuters_events else 1, \"e6_sweep\")",1,"E6 anchor truth flipped"),
("F","experiments/e6_anchoring.py","np.random.default_rng([seed, budget_k, s])","np.random.default_rng([0, budget_k, s])",1,"E6 ignores seed"),
("F","experiments/e6_anchoring.py","min(3 * budget_k, len(budget_multi_outlet_events))","len(budget_multi_outlet_events)",1,"E6 top-3k pool dropped"),
("F","experiments/runner.py","\"seed\": seed,","\"seed\": 42,",1,"manifest seed"),
("F","experiments/runner.py","json.dumps(config, sort_keys=True)","json.dumps(config)",1,"config hash key order"),
("F","experiments/__main__.py","range(args.seed, args.seed + args.n_seeds)","range(args.seed, args.seed + args.n_seeds - 1)",1,"n-seeds off by one"),
("F","experiments/__main__.py","\"min_articles_per_outlet\": 5,","\"min_articles_per_outlet\": 1,",1,"e4_uci config"),
("F","extract/atomic.py","\"negated\" if fields[\"negation\"] else \"affirmed\"","\"affirmed\"",1,"atomic polarity"),
("F","analyze/atomic_match.py","elif left.polarity != right.polarity","elif left.polarity == right.polarity",1,"contradiction inverted"),
("F","analyze/atomic_summary.py","represented_mass >= minimum_mass","True",1,"minimum mass gate dropped"),
("F","analyze/atomic_summary.py","balanced >= threshold","balanced > threshold",1,"threshold boundary"),
("F","analyze/atomic_summary.py","if atom.abstention_reason or atom.event_id is None or atom.aspect is None","if atom.event_id is None or atom.aspect is None",1,"abstained atoms summarised"),
("F","analyze/atomic_sensitivity.py","if item[1] != name","if item[1] == name",1,"leave-stratum keeps instead of leaves"),
("F","analyze/atomic_sensitivity.py","return sum(weights) ** 2 / sum(weight * weight for weight in weights)","return len(weights)",1,"effective n"),
("F","analyze/atomic_observations.py","elif conflict:","elif False:",1,"contradiction state lost"),
("F","analyze/atomic_evaluation.py","heldout_actual < 80 or adjudicated_actual < 80","heldout_actual < 80",1,"adjudication count gate"),
("F","analyze/atomic_evaluation.py","\"conflict_precision\": .95","\"conflict_precision\": .0",1,"conflict precision gate"),
("F","analyze/atomic_profiles.py","if name != family]","]",1,"leave-family-out keeps family"),
("F","analyze/panel.py","abs(sum(weights.values()) - 1.0) > 1e-9","False",1,"panel weights normalisation"),
("F","analyze/reporting_groups.py","headline.strip().casefold()","headline.strip()",1,"headline case folding"),
("F","infer/atomic_em.py","(values[state] + 1.0) / (sum(values.values()) + 3.0)","(values[state]) / (sum(values.values()) + 3.0)",1,"alpha smoothing"),
("F","export/atomic.py","estimator.get(\"mode\") == \"categorical_em\" and estimator.get(\"status\") == \"published\"","False",1,"annotation count gate on publish"),
("F","export/atomic.py","start < 0 or end < start","False",1,"span check"),
("F","export/atomic.py","if evidence[\"scope\"].get(\"event_id\") != event_id","if False",1,"evidence scope check"),
("F","export/ftc_golden.py","for k in range(1, m)","for k in range(1, m + 1)",1,"golden copies off by one"),
]
def tests_for(rel):
    stem = pathlib.Path(rel).stem
    pk = rel.replace("/", ".")[:-3]
    out = []
    for t in (ROOT/"tests").rglob("test_*.py"):
        s = t.read_text()
        par, _, last = pk.rpartition(".")
        if f"stapled.{pk}" in s or re.search(rf"from stapled\.{re.escape(par)} import [^\n]*\b{last}\b", s) if par else (f"stapled.{pk}" in s or re.search(rf"from stapled import [^\n]*\b{last}\b", s)):
            out.append(str(t))
    return sorted(out)
if __name__ == "__main__":
    out = open(sys.argv[2], "a")
    want = set(sys.argv[3].split(",")) if len(sys.argv) > 3 else None
    env = dict(os.environ, PYTHONPATH=str(ROOT/"src"), PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1")
    for n, (owner, rel, old, new, nth, desc) in enumerate(M):
        if want and owner not in want: continue
        p = ROOT/"src/stapled"/rel
        src = p.read_text()
        if src.count(old) < nth:
            print(json.dumps({"n": n, "file": rel, "desc": desc, "res": "NOMATCH"}), file=out, flush=True); continue
        idx = -1
        for _ in range(nth): idx = src.index(old, idx + 1)
        line = src[:idx].count("\n") + 1
        p.write_text(src[:idx] + new + src[idx+len(old):])
        try:
            ts = tests_for(rel)
            t0 = time.time()
            res = "NOTESTS"; tail = ""
            if ts:
                r = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *ts], cwd=ROOT, env=env, capture_output=True, text=True)
                res = "SURVIVED" if r.returncode == 0 else "killed"
                tail = [l for l in r.stdout.splitlines() if l.startswith(("FAILED", "ERROR"))][:1] or r.stdout.splitlines()[-1:]
            print(json.dumps({"n": n, "owner": owner, "file": rel, "line": line, "desc": desc, "res": res, "by": tail, "ntests": len(ts), "s": round(time.time()-t0, 1)}), file=out, flush=True)
        finally:
            p.write_text(src)
