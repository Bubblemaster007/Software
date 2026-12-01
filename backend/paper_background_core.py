"""Numerical functions extracted unchanged from the supplied AnnualBackground program.
Source and SHA256 are recorded in paper_background_source.json. MAT loading,
plotting and CLI I/O are intentionally excluded; the application supplies CSV history.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import numpy as np


@dataclass
class Build8760Config:
    data_dir: str = ""
    output_dir: str = "background_8760_outputs"
    start_time: str = "2025-01-01 00:00:00"
    random_seed: int = 42
    n_states: int = 6
    kmeans_n_init: int = 12
    kmeans_max_iter: int = 80
    transition_weight: float = 0.75
    continuity_top_k: int = 12
    continuity_temp: float = 0.25
    shape_score_weight: float = 0.70
    shape_weight_p95: float = 1.00
    shape_weight_p05: float = 1.00
    shape_weight_ramp_std: float = 1.20
    smooth_hours: int = 4
    solar_zero_before_hour: int = 6
    solar_zero_after_hour: int = 20
    boundary_target_quantile: float = 0.60
    boundary_smooth_strength: float = 0.75
    onshore_weight: float = 1.0
    offshore_weight: float = 0.6
    utility_pv_weight: float = 1.0
    distributed_pv_weight: float = 0.7
    csp_weight: float = 0.0
    wind_monthly_rebalance_strength: float = 0.85
    wind_scale_clip_min: float = 0.70
    wind_scale_clip_max: float = 1.30
    solar_monthly_rebalance_strength: float = 0.75
    solar_scale_clip_min: float = 0.75
    solar_scale_clip_max: float = 1.25
    net_monthly_rebalance_strength: float = 0.60
    net_rebalance_weight_component: float = 1.0
    net_rebalance_weight_net: float = 2.0
    net_rebalance_weight_reg: float = 0.35
    net_load_scale_clip_min: float = 0.93
    net_load_scale_clip_max: float = 1.07
    net_wind_scale_clip_min: float = 0.85
    net_wind_scale_clip_max: float = 1.15
    monthly_qmap_strength: float = 0.35
    monthly_qmap_load_mult: float = 1.00
    monthly_qmap_wind_mult: float = 0.80
    monthly_qmap_solar_mult: float = 0.00
    monthly_qmap_preserve_month_sum: bool = True
    monthly_qmap_low_q: float = 0.005
    monthly_qmap_high_q: float = 0.995
    make_plots: bool = True


def _month_vector_365() -> np.ndarray:
    month_days = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    month_vec = np.concatenate(
        [np.full(days, month, dtype=np.int32) for month, days in enumerate(month_days, start=1)]
    )
    if month_vec.size != 365:
        raise ValueError("Month calendar must be 365 days.")
    return month_vec


def _zscore(x: np.ndarray) -> np.ndarray:
    mu = x.mean(axis=0, keepdims=True)
    sd = x.std(axis=0, keepdims=True)
    return (x - mu) / (sd + 1e-8)


def _daily_features(day_profiles: np.ndarray) -> np.ndarray:
    load = day_profiles[:, :, 0]
    wind = day_profiles[:, :, 1]
    solar = day_profiles[:, :, 2]
    net = load - wind - solar

    feat = np.column_stack(
        [
            load.sum(axis=1),
            wind.sum(axis=1),
            solar.sum(axis=1),
            net.sum(axis=1),
            np.maximum(net, 0.0).sum(axis=1),
            np.abs(np.diff(net, axis=1)).mean(axis=1),
            net.max(axis=1),
        ]
    )
    return feat


def _shape_features(day_profiles: np.ndarray) -> np.ndarray:
    net = day_profiles[:, :, 0] - day_profiles[:, :, 1] - day_profiles[:, :, 2]
    ramp = np.diff(net, axis=1)
    feat = np.column_stack(
        [
            np.quantile(net, 0.95, axis=1),
            np.quantile(net, 0.05, axis=1),
            np.std(ramp, axis=1),
        ]
    )
    return feat


def _kmeans_numpy(
    x: np.ndarray,
    n_clusters: int,
    n_init: int,
    max_iter: int,
    random_seed: int,
) -> tuple[np.ndarray, np.ndarray]:
    if x.ndim != 2:
        raise ValueError("kmeans input must be 2D")
    n_samples = x.shape[0]
    if n_clusters < 2 or n_clusters > n_samples:
        raise ValueError("Invalid n_clusters")

    rng = np.random.default_rng(random_seed)
    best_labels = None
    best_centers = None
    best_inertia = np.inf

    for _ in range(n_init):
        idx = rng.choice(n_samples, size=n_clusters, replace=False)
        centers = x[idx].copy()

        for _ in range(max_iter):
            dist2 = ((x[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
            labels = dist2.argmin(axis=1)

            new_centers = np.zeros_like(centers)
            for k in range(n_clusters):
                mask = labels == k
                if mask.any():
                    new_centers[k] = x[mask].mean(axis=0)
                else:
                    far_idx = np.argmax(dist2.min(axis=1))
                    new_centers[k] = x[far_idx]

            shift = np.linalg.norm(new_centers - centers)
            centers = new_centers
            if shift < 1e-6:
                break

        dist2 = ((x[:, None, :] - centers[None, :, :]) ** 2).sum(axis=2)
        labels = dist2.argmin(axis=1)
        inertia = ((x - centers[labels]) ** 2).sum()

        if inertia < best_inertia:
            best_inertia = inertia
            best_labels = labels.copy()
            best_centers = centers.copy()

    if best_labels is None or best_centers is None:
        raise RuntimeError("KMeans failed to produce a solution")
    return best_labels.astype(np.int32), best_centers


def _build_month_freq(month_flat: np.ndarray, state_flat: np.ndarray, n_states: int) -> np.ndarray:
    freq = np.zeros((12, n_states), dtype=np.float64)
    for m in range(1, 13):
        mask = month_flat == m
        counts = np.bincount(state_flat[mask], minlength=n_states).astype(np.float64)
        s = counts.sum()
        if s > 0:
            freq[m - 1] = counts / s
        else:
            freq[m - 1] = 1.0 / n_states
    return freq


def _build_month_transition(
    month_doy: np.ndarray,
    state_yd: np.ndarray,
    month_freq: np.ndarray,
    n_states: int,
) -> np.ndarray:
    n_years = state_yd.shape[0]
    trans = np.zeros((12, n_states, n_states), dtype=np.float64)
    month_next = month_doy[1:]

    for y in range(n_years):
        s_prev = state_yd[y, :-1]
        s_next = state_yd[y, 1:]
        for m in range(1, 13):
            idx = np.where(month_next == m)[0]
            if idx.size == 0:
                continue
            np.add.at(trans[m - 1], (s_prev[idx], s_next[idx]), 1.0)

    for m in range(12):
        for s in range(n_states):
            row_sum = trans[m, s].sum()
            if row_sum > 0:
                trans[m, s] /= row_sum
            else:
                trans[m, s] = month_freq[m]
    return trans


def _sample_state_path(
    month_doy: np.ndarray,
    month_freq: np.ndarray,
    month_trans: np.ndarray,
    transition_weight: float,
    rng: np.random.Generator,
) -> np.ndarray:
    n_days = month_doy.size
    n_states = month_freq.shape[1]
    out = np.zeros(n_days, dtype=np.int32)

    for d in range(n_days):
        m_idx = month_doy[d] - 1
        if d == 0:
            p = month_freq[m_idx].copy()
        else:
            p = transition_weight * month_trans[m_idx, out[d - 1]] + (1.0 - transition_weight) * month_freq[m_idx]

        p = np.clip(p, 0.0, None)
        ps = p.sum()
        if ps <= 0:
            p = np.full(n_states, 1.0 / n_states, dtype=np.float64)
        else:
            p /= ps
        out[d] = int(rng.choice(n_states, p=p))

    return out


def _pick_profile_indices(
    day_profiles: np.ndarray,
    month_flat: np.ndarray,
    state_flat: np.ndarray,
    gen_month: np.ndarray,
    gen_state: np.ndarray,
    top_k: int,
    temp: float,
    shape_score_weight: float,
    shape_weight_p95: float,
    shape_weight_p05: float,
    shape_weight_ramp_std: float,
    rng: np.random.Generator,
) -> np.ndarray:
    n_hist = day_profiles.shape[0]
    if n_hist == 0:
        raise ValueError("No historical day profiles available")

    n_days = gen_month.size
    chosen = np.zeros(n_days, dtype=np.int32)
    pools_month = {m: np.where(month_flat == m)[0] for m in range(1, 13)}
    pools_month_state = {
        (m, s): np.where((month_flat == m) & (state_flat == s))[0]
        for m in range(1, 13)
        for s in range(int(state_flat.max()) + 1)
    }

    scale = np.std(day_profiles[:, 0, :], axis=0) + 1e-6
    shape_feat = _shape_features(day_profiles)
    shape_scale = np.std(shape_feat, axis=0) + 1e-6
    shape_weight = np.array([shape_weight_p95, shape_weight_p05, shape_weight_ramp_std], dtype=np.float64)
    shape_weight = np.maximum(shape_weight, 0.0)
    if shape_weight.sum() <= 0:
        shape_weight = np.ones_like(shape_weight)
    shape_weight = shape_weight / shape_weight.sum()

    global_shape_target = np.median(shape_feat, axis=0)
    month_shape_target = {}
    month_state_shape_target = {}
    for m in range(1, 13):
        pool_m = pools_month.get(m, np.array([], dtype=np.int32))
        if pool_m.size > 0:
            month_shape_target[m] = np.median(shape_feat[pool_m], axis=0)
        else:
            month_shape_target[m] = global_shape_target

    n_states = int(state_flat.max()) + 1
    for m in range(1, 13):
        for s in range(n_states):
            pool_ms = pools_month_state.get((m, s), np.array([], dtype=np.int32))
            if pool_ms.size > 0:
                month_state_shape_target[(m, s)] = np.median(shape_feat[pool_ms], axis=0)
            else:
                month_state_shape_target[(m, s)] = month_shape_target[m]

    top_k = max(1, int(top_k))
    temp = max(1e-6, float(temp))
    shape_score_weight = max(0.0, float(shape_score_weight))

    selected_profiles = np.zeros((n_days, 24, 3), dtype=np.float64)
    for d in range(n_days):
        m = int(gen_month[d])
        s = int(gen_state[d])
        cands = pools_month_state.get((m, s), np.array([], dtype=np.int32))
        if cands.size == 0:
            cands = pools_month.get(m, np.array([], dtype=np.int32))
        if cands.size == 0:
            cands = np.arange(n_hist, dtype=np.int32)

        if d == 0:
            continuity_score = np.zeros(cands.size, dtype=np.float64)
        else:
            prev_last = selected_profiles[d - 1, -1, :]
            start_vals = day_profiles[cands, 0, :]
            continuity_score = np.sum(np.abs(start_vals - prev_last[None, :]) / scale[None, :], axis=1)

        target_shape = month_state_shape_target.get((m, s), month_shape_target.get(m, global_shape_target))
        shape_score = np.sum(
            np.abs(shape_feat[cands] - target_shape[None, :]) / shape_scale[None, :] * shape_weight[None, :],
            axis=1,
        )
        score = continuity_score + shape_score_weight * shape_score

        if cands.size > top_k:
            keep = np.argpartition(score, top_k - 1)[:top_k]
            cands = cands[keep]
            score = score[keep]

        score = score - score.min()
        w = np.exp(-score / temp)
        if np.isfinite(w).all() and w.sum() > 0:
            w /= w.sum()
            idx = int(rng.choice(cands, p=w))
        else:
            idx = int(rng.choice(cands))

        chosen[d] = idx
        selected_profiles[d] = day_profiles[idx]

    return chosen


def _rebalance_wind_monthly(
    hourly: np.ndarray,
    hist_wind_hourly: np.ndarray,
    month_doy: np.ndarray,
    strength: float,
    clip_min: float,
    clip_max: float,
) -> tuple[np.ndarray, np.ndarray]:
    out = hourly.copy()
    if strength <= 0:
        return out, np.ones(12, dtype=np.float64)

    month_hour = np.repeat(month_doy, 24)
    scales = np.ones(12, dtype=np.float64)
    hist_monthly = np.zeros((hist_wind_hourly.shape[0], 12), dtype=np.float64)
    gen_monthly = np.zeros(12, dtype=np.float64)

    for m in range(1, 13):
        mask = month_hour == m
        hist_monthly[:, m - 1] = hist_wind_hourly[:, mask].sum(axis=1)
        gen_monthly[m - 1] = out[mask, 1].sum()

    target = np.median(hist_monthly, axis=0)
    ratio = target / (gen_monthly + 1e-12)
    ratio = np.clip(ratio, clip_min, clip_max)
    scales = 1.0 + strength * (ratio - 1.0)

    for m in range(1, 13):
        mask = month_hour == m
        out[mask, 1] *= scales[m - 1]

    out[:, 1] = np.clip(out[:, 1], 0.0, None)
    return out, scales


def _rebalance_solar_monthly(
    hourly: np.ndarray,
    hist_solar_hourly: np.ndarray,
    month_doy: np.ndarray,
    strength: float,
    clip_min: float,
    clip_max: float,
) -> tuple[np.ndarray, np.ndarray]:
    out = hourly.copy()
    if strength <= 0:
        return out, np.ones(12, dtype=np.float64)

    month_hour = np.repeat(month_doy, 24)
    scales = np.ones(12, dtype=np.float64)
    hist_monthly = np.zeros((hist_solar_hourly.shape[0], 12), dtype=np.float64)
    gen_monthly = np.zeros(12, dtype=np.float64)

    for m in range(1, 13):
        mask = month_hour == m
        hist_monthly[:, m - 1] = hist_solar_hourly[:, mask].sum(axis=1)
        gen_monthly[m - 1] = out[mask, 2].sum()

    target = np.median(hist_monthly, axis=0)
    ratio = target / (gen_monthly + 1e-12)
    ratio = np.clip(ratio, clip_min, clip_max)
    scales = 1.0 + strength * (ratio - 1.0)

    for m in range(1, 13):
        mask = month_hour == m
        out[mask, 2] *= scales[m - 1]

    out[:, 2] = np.clip(out[:, 2], 0.0, None)
    return out, scales


def _rebalance_netload_monthly_load_wind(
    hourly: np.ndarray,
    hist_hourly: np.ndarray,
    month_doy: np.ndarray,
    strength: float,
    weight_component: float,
    weight_net: float,
    weight_reg: float,
    load_clip_min: float,
    load_clip_max: float,
    wind_clip_min: float,
    wind_clip_max: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    out = hourly.copy()
    load_scales = np.ones(12, dtype=np.float64)
    wind_scales = np.ones(12, dtype=np.float64)
    if strength <= 0:
        return out, load_scales, wind_scales

    month_hour = np.repeat(month_doy, 24)
    w_c = max(0.0, float(weight_component))
    w_n = max(0.0, float(weight_net))
    w_r = max(0.0, float(weight_reg))

    hist_load_med = np.zeros(12, dtype=np.float64)
    hist_wind_med = np.zeros(12, dtype=np.float64)
    hist_net_med = np.zeros(12, dtype=np.float64)

    for m in range(1, 13):
        mask = month_hour == m
        h_load = hist_hourly[:, mask, 0].sum(axis=1)
        h_wind = hist_hourly[:, mask, 1].sum(axis=1)
        h_solar = hist_hourly[:, mask, 2].sum(axis=1)
        hist_load_med[m - 1] = np.median(h_load)
        hist_wind_med[m - 1] = np.median(h_wind)
        hist_net_med[m - 1] = np.median(h_load - h_wind - h_solar)

    eps = 1e-8
    for m in range(1, 13):
        mask = month_hour == m
        l = float(out[mask, 0].sum())
        w = float(out[mask, 1].sum())
        s = float(out[mask, 2].sum())
        lt = float(hist_load_med[m - 1])
        wt = float(hist_wind_med[m - 1])
        nt = float(hist_net_med[m - 1])

        # Solve monthly scales (a for load, b for wind):
        # min w_c*(a*l-lt)^2 + w_c*(b*w-wt)^2 + w_n*(a*l-b*w-(nt+s))^2 + w_r*((a-1)^2+(b-1)^2)
        a_l = max(abs(l), eps)
        b_w = max(abs(w), eps)
        A = np.array(
            [
                [np.sqrt(w_c) * a_l, 0.0],
                [0.0, np.sqrt(w_c) * b_w],
                [np.sqrt(w_n) * a_l, -np.sqrt(w_n) * b_w],
                [np.sqrt(w_r), 0.0],
                [0.0, np.sqrt(w_r)],
            ],
            dtype=np.float64,
        )
        y = np.array(
            [
                np.sqrt(w_c) * lt,
                np.sqrt(w_c) * wt,
                np.sqrt(w_n) * (nt + s),
                np.sqrt(w_r) * 1.0,
                np.sqrt(w_r) * 1.0,
            ],
            dtype=np.float64,
        )

        x, _, _, _ = np.linalg.lstsq(A, y, rcond=None)
        a_opt = float(x[0])
        b_opt = float(x[1])

        a = 1.0 + float(strength) * (a_opt - 1.0)
        b = 1.0 + float(strength) * (b_opt - 1.0)
        a = float(np.clip(a, load_clip_min, load_clip_max))
        b = float(np.clip(b, wind_clip_min, wind_clip_max))

        out[mask, 0] *= a
        out[mask, 1] *= b
        load_scales[m - 1] = a
        wind_scales[m - 1] = b

    out[:, 0] = np.clip(out[:, 0], 0.0, None)
    out[:, 1] = np.clip(out[:, 1], 0.0, None)
    return out, load_scales, wind_scales


def _monthly_quantile_mapping(
    hourly: np.ndarray,
    hist_hourly: np.ndarray,
    month_doy: np.ndarray,
    strength: float,
    load_mult: float,
    wind_mult: float,
    solar_mult: float,
    preserve_month_sum: bool,
    low_q: float,
    high_q: float,
) -> tuple[np.ndarray, np.ndarray]:
    out = hourly.copy()
    shift_abs = np.zeros((12, 3), dtype=np.float64)
    if strength <= 0:
        return out, shift_abs

    low_q = float(np.clip(low_q, 0.0, 0.49))
    high_q = float(np.clip(high_q, 0.51, 1.0))
    if high_q <= low_q:
        high_q = min(1.0, low_q + 0.1)
    strength = float(np.clip(strength, 0.0, 1.0))
    channel_strength = np.array(
        [
            strength * max(0.0, float(load_mult)),
            strength * max(0.0, float(wind_mult)),
            strength * max(0.0, float(solar_mult)),
        ],
        dtype=np.float64,
    )
    channel_strength = np.clip(channel_strength, 0.0, 1.0)

    month_hour = np.repeat(month_doy, 24)
    for m in range(1, 13):
        mask = month_hour == m
        if mask.sum() < 8:
            continue

        for i in range(3):
            if channel_strength[i] <= 0:
                continue
            g = out[mask, i]
            h = hist_hourly[:, mask, i].reshape(-1)
            if g.size < 8 or h.size < 32:
                continue

            before_sum = float(g.sum())
            g_sorted = np.sort(g)
            cdf = np.searchsorted(g_sorted, g, side="right").astype(np.float64) / max(len(g_sorted), 1)
            cdf = np.clip(cdf, low_q, high_q)

            target = np.quantile(h, cdf)
            mapped = (1.0 - channel_strength[i]) * g + channel_strength[i] * target
            if preserve_month_sum and before_sum > 0:
                scale = before_sum / max(float(mapped.sum()), 1e-12)
                mapped = mapped * scale
            shift_abs[m - 1, i] = float(np.mean(np.abs(mapped - g)))
            out[mask, i] = mapped

    out = np.clip(out, 0.0, None)
    return out, shift_abs


def _smooth_day_boundaries(
    hourly: np.ndarray,
    smooth_hours: int,
    hist_boundary_jumps: Optional[np.ndarray] = None,
    target_quantile: float = 0.60,
    smooth_strength: float = 0.75,
) -> np.ndarray:
    if smooth_hours <= 0 or smooth_strength <= 0:
        return hourly

    target_quantile = float(np.clip(target_quantile, 0.05, 0.95))
    if hist_boundary_jumps is not None and hist_boundary_jumps.size > 0:
        target_jump = float(np.quantile(hist_boundary_jumps, target_quantile))
    else:
        target_jump = 0.0

    out = hourly.copy()
    n = out.shape[0]
    for b in range(24, n, 24):
        k = min(int(smooth_hours), n - b)
        if k <= 0:
            continue

        delta = out[b, :] - out[b - 1, :]
        jump = float(np.linalg.norm(delta))
        if target_jump > 0:
            excess = max(0.0, jump - target_jump)
            if excess <= 0:
                continue
            alpha = smooth_strength * (excess / (jump + 1e-12))
        else:
            alpha = smooth_strength

        taper = np.linspace(1.0, 0.0, num=k, endpoint=False)
        out[b : b + k, :] -= taper[:, None] * alpha * delta[None, :]

    return np.clip(out, 0.0, None)


def _enforce_solar_night_zero(hourly: np.ndarray, cfg: Build8760Config) -> np.ndarray:
    out = np.asarray(hourly, dtype=np.float64).copy()
    h0 = int(np.clip(cfg.solar_zero_before_hour, 0, 23))
    h1 = int(np.clip(cfg.solar_zero_after_hour, 1, 24))
    if h1 <= h0:
        h1 = min(24, h0 + 1)
    hh = np.arange(out.shape[0], dtype=np.int32) % 24
    night = (hh < h0) | (hh >= h1)
    out[night, 2] = 0.0
    return np.clip(out, 0.0, None)
