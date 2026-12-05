"""Statistical evidence from the CausalGrade research implementation."""

from __future__ import annotations

import copy
import itertools
import json
import numpy as np
from scipy import stats
from sklearn.kernel_approximation import Nystroem
from sklearn.linear_model import Ridge
from sklearn.model_selection import KFold
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

REPORT_NOTES = (
    'Observational evidence only. Variables are anonymous; their names do not encode causal order. '
    'Pearson and Spearman associations do not establish causation or direction. '
    'Partial correlations and Fisher-Z p-values are linear/Gaussian approximations, not general nonlinear conditional-independence tests. '
    'Searching conditioning sets selects the minimum absolute partial correlation; its p-value is unadjusted and not a confirmatory test. '
    'Conditioning can introduce collider bias. '
    'Cross-fitted bivariate nonlinear regressions describe directional asymmetry but cannot distinguish all direct effects, indirect paths, and common-cause associations. '
    'Residual HSIC here is normalized centered RBF kernel alignment (0 to 1), not a p-value. Lower values mean weaker detected residual-input dependence. '
    'R2 is out-of-fold predictive fit; it can be negative. All diagnostics use the current table only. '
    'CDFM probabilities are model scores, not verified causal probabilities. Missing diagnostics are null with reasons.'
)


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k,v in value.items()}
    if isinstance(value, (list,tuple)):
        return [rounded(v) for v in value]
    if isinstance(value, (float,np.floating)):
        return round(float(value),6) if np.isfinite(value) else None
    if isinstance(value, np.integer):
        return int(value)
    return value


def partial(correlation, i, j, conditioning):
    idx = [i,j] + list(conditioning)
    inv = np.linalg.inv(correlation[np.ix_(idx,idx)])
    denom = np.sqrt(inv[0,0]*inv[1,1])
    if not np.isfinite(denom) or denom <= 0:
        raise ValueError('nonpositive partial-correlation precision')
    return float(np.clip(-inv[0,1]/denom,-1,1))


def fisher_p(rho, n, conditioning_size):
    z = abs(np.arctanh(np.clip(rho,-1+1e-12,1-1e-12))) * np.sqrt(n-conditioning_size-3)
    return float(2*stats.norm.sf(z))


def centered_kernel(values):
    values = np.asarray(values,dtype=np.float64).reshape(-1)
    if not np.isfinite(values).all():
        raise ValueError("nonfinite kernel values")
    dist2 = (values[:,None]-values[None,:])**2
    positive = dist2[np.triu_indices(len(values),1)]
    positive = positive[positive>0]
    if not len(positive):
        raise ValueError('constant vector has no positive median bandwidth')
    sigma2 = float(np.median(positive))
    kernel = np.exp(-dist2/(2*max(sigma2,1e-12)))
    kernel -= kernel.mean(axis=0,keepdims=True) + kernel.mean(axis=1,keepdims=True) - kernel.mean()
    norm = float(np.sqrt(np.einsum('ij,ij->',kernel,kernel)))
    if norm <= 1e-12:
        raise ValueError('zero centered-kernel norm')
    return kernel/norm


def summarize(x, index, spec):
    N, D, NAMES = spec.n_samples, spec.n_variables, spec.names
    x = np.asarray(x,dtype=np.float64)
    if x.shape != (N,D) or not np.isfinite(x).all():
        raise ValueError('Expected finite configured observation matrix')
    failures = []
    univariate = []
    quantiles = [0,.05,.25,.5,.75,.95,1]
    for i in range(D):
        col = x[:,i]
        if np.std(col) == 0:
            failures.append({"variable":NAMES[i], "diagnostic":"constant_variable", "reason":"Constant column: skewness, kurtosis and correlations are undefined"})
        univariate.append([NAMES[i],len(col),0.0,float(col.mean()),float(col.std(ddof=1)),
                           *np.quantile(col,quantiles).tolist(),float(stats.skew(col,bias=False)),
                           float(stats.kurtosis(col,bias=False,fisher=True))])
    corr = np.corrcoef(x,rowvar=False)
    spearman = np.eye(D)
    for i,j in itertools.combinations(range(D),2):
        spearman[i,j] = spearman[j,i] = stats.spearmanr(x[:,i],x[:,j]).statistic
    pairs, conditional = [], []
    for i,j in itertools.combinations(range(D),2):
        remaining = [z for z in range(D) if z not in [i,j]]
        entries = []
        for size in range(3):
            for cond in itertools.combinations(remaining,size):
                try:
                    rho = partial(corr,i,j,cond)
                    entry = {'source':NAMES[i],'target':NAMES[j], 'conditioned_on':[NAMES[z] for z in cond],
                             'partial_r':rho,'fisher_z_p':fisher_p(rho,N,size),'reason':None}
                    entries.append(entry)
                except (ValueError,np.linalg.LinAlgError) as exc:
                    entry = {'source':NAMES[i],'target':NAMES[j], 'conditioned_on':[NAMES[z] for z in cond],
                             'partial_r':None,'fisher_z_p':None,'reason':str(exc)}
                    failures.append(entry)
                conditional.append(entry)
        best = min(entries,key=lambda row:abs(row['partial_r'])) if entries else None
        try:
            full = partial(corr,i,j,remaining)
        except (ValueError,np.linalg.LinAlgError) as exc:
            full = None
            failures.append({'source':NAMES[i],'target':NAMES[j],'diagnostic':'full_partial','reason':str(exc)})
        pairs.append([NAMES[i],NAMES[j],float(corr[i,j]),float(spearman[i,j]),full,
                      best['partial_r'] if best else None,best['conditioned_on'] if best else None,
                      best['fisher_z_p'] if best else None, sum(row['fisher_z_p']>=.05 for row in entries),len(entries)])
    fold_seed = int(spec.rng(index, 5).integers(0,2**31-1))
    folds = list(KFold(n_splits=5,shuffle=True,random_state=fold_seed).split(x))
    fold_ids = np.zeros(N,dtype=np.int8)
    oof = np.full((N,D,D),np.nan,dtype=np.float64)
    direction_rows = []
    kernels = []
    for i in range(D):
        try:
            kernels.append(centered_kernel(x[:,i]))
        except ValueError as exc:
            kernels.append(None)
            failures.append({'variable':NAMES[i],'diagnostic':'input_kernel','reason':str(exc)})
    with threadpool_limits(limits=1):
        for source in range(D):
            targets = [j for j in range(D) if j != source]
            try:
                for fold,(train,test) in enumerate(folds):
                    fold_ids[test] = fold
                    x_scaler = StandardScaler().fit(x[train,source,None])
                    y_scaler = StandardScaler().fit(x[np.ix_(train,targets)])
                    feature_seed = int(spec.rng(index, 600, source, fold).integers(0,2**31-1))
                    features = Nystroem(kernel='rbf',gamma=.5,n_components=min(32,len(train)),random_state=feature_seed)
                    train_phi = features.fit_transform(x_scaler.transform(x[train,source,None]))
                    test_phi = features.transform(x_scaler.transform(x[test,source,None]))
                    model = Ridge(alpha=1.0).fit(train_phi,y_scaler.transform(x[np.ix_(train,targets)]))
                    predicted = y_scaler.inverse_transform(model.predict(test_phi))
                    for j,target in enumerate(targets):
                        oof[test,source,target] = predicted[:,j]
            except Exception as exc:
                failures.append({'source':NAMES[source],'diagnostic':'crossfit','reason':type(exc).__name__+': '+str(exc)})
            for target in targets:
                predicted = oof[:,source,target]
                if not np.isfinite(predicted).all():
                    direction_rows.append([NAMES[source],NAMES[target],None,None,None,'crossfit unavailable'])
                    continue
                residual = x[:,target]-predicted
                try:
                    r2 = 1-float(residual@residual)/float(np.sum((x[:,target]-x[:,target].mean())**2))
                    residual_rho = float(stats.spearmanr(x[:,source],residual).statistic)
                    if kernels[source] is None:
                        raise ValueError('input kernel unavailable')
                    residual_kernel = centered_kernel(residual)
                    hsic = float(np.clip(np.einsum('ij,ij->',kernels[source],residual_kernel),0,1))
                    direction_rows.append([NAMES[source],NAMES[target],r2,residual_rho,hsic,None])
                except (ValueError, ZeroDivisionError) as exc:
                    direction_rows.append([NAMES[source],NAMES[target],None,None,None,str(exc)])
                    failures.append({'source':NAMES[source],'target':NAMES[target],'diagnostic':'residual','reason':str(exc)})
    report = {
        'observations':N,'variables':NAMES,'evidence_notes':REPORT_NOTES,
        'univariate_columns':['variable','n','missing_fraction','mean','sample_sd','q0','q05','q25','q50','q75','q95','q100','skew','excess_kurtosis'],
        'univariate':univariate,
        'pair_columns':['variable_a','variable_b','pearson_r','spearman_r',f'partial_r_given_all_other_{D-2}',
                        'min_abs_partial_r_signed','selected_conditioning_set','selected_fisher_z_p_unadjusted',
                        'sets_with_p_ge_005','sets_evaluated'],
        'pairs':pairs,
        'direction_columns':['regressor','response','out_of_fold_R2','input_residual_spearman','normalized_HSIC','missing_reason'],
        'directions':direction_rows,
        'method':'5-fold shuffled cross-fitting; fold-only X/y standardization; RBF Nystroem 32 gamma=.5; Ridge alpha=1; RBF residual dependence uses all 1000 rows',
        'failures':failures,
    }
    return report,conditional,oof,fold_ids


SETTINGS = {
    'nonlinear_association':'normalized full RBF kernel alignment; median positive distance bandwidth; all 1000 rows',
    'kci':{'implementation':'full-Gram CUDA float64 port of causal-learn 0.1.4.5 KCI_CInd',
           'n':1000, 'approximation':'official default gamma approximation to the null, not a low-rank or subsampled kernel',
           'epsilon':.001, 'relative_eigenvalue_cutoff':1e-5, 'kernel_width':'reference empirical rule',
           'conditioning_sets':'top one and top two remaining variables ranked by min(HSIC(Xi,Z),HSIC(Xj,Z)), plus all other variables; ties by variable index',
           'ordering':'smaller variable index is the augmented X argument; this is not causal ordering',
           'pvalue_interpretation':'unadjusted, exploratory; selected conditioning sets; p>=.05 is non-rejection, not evidence of absence'},
    'increment':{'Z':'all other variables excluding the source and target; listed explicitly per direction',
                 'regressor':'128 RBF Nystroem features; gamma=1/input_dimension; Ridge alpha=1',
                 'folds':5, 'repeats':2, 'standardization':'training-fold predictors and target only',
                 'gain':'(MSE_Z - MSE_Z_plus_source)/MSE_Z; positive means additional predictive information',
                 'bootstrap':200, 'bootstrap_unit':'paired held-out row losses, averaged over the two fixed OOF fits',
                 'interval':'percentile 95%; conditional on fitted models, excludes refitting uncertainty'},
    'stability':{'kernel_subsamples':20, 'fraction':.8, 'replacement':False,
                 'range':'empirical 10th/90th percentiles; descriptive, not a confidence interval',
                 'direction':'cached original OOF residual fits; reverse-minus-forward normalized HSIC',
                 'refit_variation':'two repeated five-fold incremental fits; fraction of ten folds with positive gain'},
    'report_precision':{'legacy':6, 'new_diagnostics':5},
}

NOTES = (
    'KCI: full-data/full-Gram Gaussian test with reference gamma null approximation. '
    'Z sets are the top one/top two shared-kernel-association covariates and all other variables; each is explicitly listed. '
    'P-values are unadjusted after data-dependent Z selection. p>=.05 means non-rejection, NOT proof of independence or no edge. '
    'Conflicting p-values across Z sets are not votes about direct causation; colliders/descendants may distort conditioning. '
    'Positive incremental MSE gain is predictive information, NOT a direct effect. Its paired-row bootstrap conditions on fitted predictors. '
    'Positive reverse-minus-forward residual HSIC favors the proposed direction only under adequate additive-noise fits. '
    'Kernel/direction q10-q90 ranges use 20 shared 80% row subsamples with fixed residual fits; they are descriptive, not confidence intervals. '
    'KCI entry indices are zero-based. New diagnostics round to five decimals; zero p can mean below rounding precision.'
)


def alignment(a, b):
    if a is None or b is None:
        return float("nan")
    denominator = np.linalg.norm(a)*np.linalg.norm(b)
    if not np.isfinite(denominator) or denominator <= 1e-12:
        raise ValueError('Undefined kernel alignment')
    return float(np.clip(np.einsum('ij,ij->', a, b)/denominator, 0, 1))


def subset_center(kernel, indices):
    if kernel is None:
        return None
    k = kernel[np.ix_(indices, indices)].copy()
    return k-k.mean(0, keepdims=True)-k.mean(1, keepdims=True)+k.mean()


def compact_report(report):
    compact = rounded(report)
    def new_values(value):
        if isinstance(value, list):
            return [new_values(v) for v in value]
        if isinstance(value, float):
            return round(value, 5)
        return value
    for row in compact['pairs']:
        row[10:] = new_values(row[10:])
    for row in compact['directions']:
        row[6:] = new_values(row[6:])
    return compact


def conditioning_sets(i, j, associations):
    D = len(associations)
    others = [k for k in range(D) if k not in (i, j)]
    ranked = sorted(others, key=lambda k:(-min(associations[i, k], associations[j, k]), k))
    return [ranked[:1], sorted(ranked[:2]), others]


def crossfit_incremental(x, index, spec, components=128):
    D, MASK = spec.n_variables, spec.mask
    """Shared full models per target and reduced multioutput models per pair."""
    n = len(x)
    full = np.full((2, n, D), np.nan)
    reduced = np.full((2, n, D, D), np.nan)
    fold_ids = np.empty((2, n), dtype=np.int8)
    for repeat in range(2):
        split_seed = int(spec.rng(index, 2100, repeat).integers(0, 2**31-1))
        folds = list(KFold(5, shuffle=True, random_state=split_seed).split(x))
        jobs = [(tuple(k for k in range(D) if k != j), (j,), None) for j in range(D)]
        jobs += [(tuple(k for k in range(D) if k not in (i, j)), (i, j), (i, j))
                 for i, j in itertools.combinations(range(D), 2)]
        for job_id, (features, targets, pair) in enumerate(jobs):
            for fold, (train, test) in enumerate(folds):
                fold_ids[repeat, test] = fold
                xs = StandardScaler().fit(x[np.ix_(train, features)])
                ys = StandardScaler().fit(x[np.ix_(train, targets)])
                seed = int(spec.rng(index, 2200, repeat, job_id, fold).integers(0, 2**31-1))
                mapping = Nystroem(kernel='rbf', gamma=1/len(features), n_components=min(components, len(train)), random_state=seed)
                phi = mapping.fit_transform(xs.transform(x[np.ix_(train, features)]))
                model = Ridge(alpha=1).fit(phi, ys.transform(x[np.ix_(train, targets)]))
                pred = ys.inverse_transform(model.predict(mapping.transform(xs.transform(x[np.ix_(test, features)]))).reshape(len(test), len(targets)))
                if pair is None:
                    full[repeat, test, targets[0]] = pred[:, 0]
                else:
                    i, j = pair
                    reduced[repeat, test, j, i] = pred[:, 0]
                    reduced[repeat, test, i, j] = pred[:, 1]
    if not np.isfinite(full).all() or not np.isfinite(reduced[:, :, MASK]).all():
        raise ValueError('Incomplete cross-fitted predictions')
    return full, reduced, fold_ids


def gain_summary(y, baseline, augmented, folds, bootstrap_indices):
    base_loss = (y[None, :]-baseline)**2
    aug_loss = (y[None, :]-augmented)**2
    base_mse, aug_mse = float(base_loss.mean()), float(aug_loss.mean())
    if base_mse <= 1e-14:
        raise ValueError('Baseline prediction has zero MSE')
    delta = (base_mse-aug_mse)/base_mse
    per_row_base, per_row_aug = base_loss.mean(0), aug_loss.mean(0)
    boot_base = per_row_base[bootstrap_indices].mean(1)
    boot_aug = per_row_aug[bootstrap_indices].mean(1)
    gains = (boot_base-boot_aug)/np.maximum(boot_base, 1e-14)
    fold_gains = []
    for repeat in range(2):
        for fold in range(5):
            take = folds[repeat] == fold
            b, a = base_loss[repeat, take].mean(), aug_loss[repeat, take].mean()
            fold_gains.append(float((b-a)/max(b, 1e-14)))
    return {'baseline_mse':base_mse, 'augmented_mse':aug_mse, 'relative_gain':float(delta),
            'gain_ci95':np.quantile(gains, [.025, .975]).tolist(),
            'positive_fold_fraction':float(np.mean(np.asarray(fold_gains)>0)), 'fold_gains':fold_gains}


def enrich(x, index, old_report, old_oof, spec, kci_compute):
    N, D, NAMES, EDGES = spec.n_samples, spec.n_variables, spec.names, spec.edges
    if x.shape != (N, D) or not np.isfinite(x).all():
        raise ValueError('Expected the configured finite data table')
    report = copy.deepcopy(old_report)
    report['evidence_notes'] += ' '+NOTES
    report['method'] += ('; KCI: 3 Z sets, empirical width, epsilon=.001, eigen cutoff=1e-5, gamma null. '
                        'Increment: 2x5-fold train-only standardization, Nystroem128 gamma=1/input_dimension, Ridge1; '
                        'relative gain=(MSE_Z-MSE_Z+source)/MSE_Z; 200 paired-row bootstrap draws, 95% percentile interval.')
    kernels = []
    for i in range(D):
        try:
            kernels.append(centered_kernel(x[:, i]))
        except ValueError as exc:
            kernels.append(None)
            report['failures'].append({'variable':NAMES[i], 'diagnostic':'kernel', 'reason':str(exc)})
    association = np.eye(D)
    for i, j in itertools.combinations(range(D), 2):
        association[i, j] = association[j, i] = alignment(kernels[i], kernels[j])
    generator = spec.rng(index, 2500)
    samples = np.stack([np.sort(generator.choice(N, int(.8*N), replace=False)) for _ in range(20)])
    assoc_sub = np.zeros((20, D, D))
    residual_sub = np.full((20, D, D), np.nan)
    for b, take in enumerate(samples):
        sub = [subset_center(k, take) for k in kernels]
        for i, j in itertools.combinations(range(D), 2):
            assoc_sub[b, i, j] = assoc_sub[b, j, i] = alignment(sub[i], sub[j])
    # Stream one residual kernel; never retain the 90 full residual matrices.
    for i, j in EDGES:
        try:
            residual_kernel = centered_kernel(x[:, j]-old_oof[:, i, j])
        except ValueError as exc:
            residual_kernel = None
            report['failures'].append({'source':NAMES[i], 'target':NAMES[j], 'diagnostic':'residual_stability', 'reason':str(exc)})
        for b, take in enumerate(samples):
            residual_sub[b, i, j] = alignment(subset_center(kernels[i], take), subset_center(residual_kernel, take))
        del residual_kernel
    jobs = [(i,j,z) for i,j in itertools.combinations(range(D),2)
            for z in conditioning_sets(i,j,association)]
    results = iter(kci_compute(x, jobs))
    details = []
    report['pair_columns'] += ['nonlinear_normalized_HSIC', 'HSIC_subsample_q10_q90',
                               'KCI_entries_each_Z_p_strength', 'KCI_entry_indices_p_lt_005', 'KCI_entry_indices_p_ge_005']
    for row in report['pairs']:
        i, j = NAMES.index(row[0]), NAMES.index(row[1])
        entries, reject, nonreject = [], [], []
        for z in conditioning_sets(i, j, association):
            names = [NAMES[k] for k in z]
            try:
                value = next(results)
                if "error" in value:
                    raise ValueError(value["error"])
                entries.append([names, value['p'], value['normalized_strength']])
                (reject if value['p'] < .05 else nonreject).append(len(entries)-1)
                details.append({'source':NAMES[i], 'target':NAMES[j], 'Z':names, **value})
            except (ValueError, np.linalg.LinAlgError) as exc:
                entries.append([names, None, None])
                details.append({'source':NAMES[i], 'target':NAMES[j], 'Z':names, 'p':None, 'normalized_strength':None, 'n':N, 'error':str(exc)})
                report['failures'].append({'pair':[NAMES[i], NAMES[j]], 'Z':names, 'diagnostic':'KCI', 'reason':str(exc)})
        row += [association[i, j], np.quantile(assoc_sub[:, i, j], [.1, .9]).tolist(), entries, reject, nonreject]
    full, reduced, folds = crossfit_incremental(x, index, spec)
    boot = spec.rng(index, 2600).integers(0, N, size=(200, N))
    report['direction_columns'] += ['increment_Z', 'MSE_Z', 'MSE_Z_plus_source', 'relative_MSE_gain',
                                    'gain_conditional_bootstrap_ci95', 'fraction_positive_gain_folds',
                                    'reverse_residual_HSIC', 'reverse_minus_forward_HSIC',
                                    'HSIC_delta_subsample_q10_q90']
    direction_by_pair = {(NAMES.index(r[0]), NAMES.index(r[1])):r for r in old_report['directions']}
    gains = []
    for row in report['directions']:
        i, j = NAMES.index(row[0]), NAMES.index(row[1])
        z = [NAMES[k] for k in range(D) if k not in (i, j)]
        try:
            value = gain_summary(x[:, j], reduced[:, :, i, j], full[:, :, j], folds, boot)
        except ValueError as exc:
            value = dict(baseline_mse=None, augmented_mse=None, relative_gain=None,
                         gain_ci95=None, positive_fold_fraction=None, fold_gains=None)
            report['failures'].append({'source':NAMES[i], 'target':NAMES[j], 'diagnostic':'increment', 'reason':str(exc)})
        reverse_hsic = direction_by_pair[j, i][4]
        delta = reverse_hsic-row[4] if reverse_hsic is not None and row[4] is not None else None
        delta_sub = residual_sub[:, j, i]-residual_sub[:, i, j]
        row += [z, value['baseline_mse'], value['augmented_mse'], value['relative_gain'],
                value['gain_ci95'], value['positive_fold_fraction'], reverse_hsic, delta,
                np.quantile(delta_sub, [.1, .9]).tolist()]
        gains.append({'source':NAMES[i], 'target':NAMES[j], 'Z':z, **value})
    artifacts = {'full_predictions':full, 'reduced_predictions':reduced, 'fold_ids':folds,
                 'subsample_indices':samples, 'bootstrap_indices':boot,
                 'association_subsamples':assoc_sub, 'residual_HSIC_subsamples':residual_sub}
    return report, {'kci':details, 'increments':gains}, artifacts


def local_kci(x, jobs):
    """Explicit local CUDA entry, useful for independent preflight controls."""
    from ._kci import CudaKCI
    try:
        tester = CudaKCI(x)
    except ValueError as exc:
        return [{'error':str(exc)} for _ in jobs]
    values = []
    for i,j,z in jobs:
        try:
            values.append(tester.compute(i,j,z))
        except (ValueError, np.linalg.LinAlgError) as exc:
            values.append({'error': str(exc)})
    return values


def build_report(x, index, spec, kci_compute=None):
    with threadpool_limits(limits=1):
        old, conditional, oof, old_folds = summarize(x,index,spec)
        report, details, artifacts = enrich(x,index,old,oof,spec,kci_compute or local_kci)
    report['evidence_notes'] += (' Discrete numeric encodings, measurement error and temporal dependence can invalidate diagnostic assumptions. '
        'Shuffled folds and row bootstrap do not account for temporal dependence; no lag-specific diagnostics are supplied.')
    artifacts.update(out_of_fold_predictions=oof, old_oof=oof, bivariate_fold_ids=old_folds)
    details.update(conditional_diagnostics=conditional, full_precision_report=report)
    return compact_report(report), finite_json(details), artifacts


def finite_json(value):
    """Preserve full precision while representing undefined statistics as JSON null."""
    if isinstance(value,dict):
        return {k:finite_json(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):
        return [finite_json(v) for v in value]
    if isinstance(value,(float,np.floating)):
        return float(value) if np.isfinite(value) else None
    if isinstance(value,np.integer):
        return int(value)
    return value
