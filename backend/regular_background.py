"""Validated historical CSV adapter for the supplied paper's numerical method."""
from dataclasses import asdict
import calendar
import numpy as np
import pandas as pd
from backend.paper_background_core import Build8760Config
from backend import paper_background_core as core

VERSION = 'kmeans-markov-monthly-rebalance.staged.v1'

def generate_regular(frame, year, seed=42, drop_feb29=False, solar_start=6, solar_end=20):
    if calendar.isleap(year):
        raise ValueError('8760小时输出须选择非闰水平年')
    years = sorted(frame.timestamp.dt.year.unique().tolist())
    arrays=[]; removed=0
    for y in years:
        block=frame.loc[frame.timestamp.dt.year==y]
        expected=pd.date_range(f'{y}-01-01',f'{y+1}-01-01',freq='h',inclusive='left')
        if not pd.DatetimeIndex(block.timestamp).equals(expected):
            raise ValueError(f'历史输入须为完整日历年：{y}年不完整；请在数据准备中导入完整年度，不重复或补齐短序列')
        if calendar.isleap(y):
            if not drop_feb29:
                raise ValueError('历史输入包含闰年；请明确同意仅在模型训练副本中移除2月29日，原始历史保留')
            block=block.loc[~((block.timestamp.dt.month==2)&(block.timestamp.dt.day==29))];removed+=24
        arrays.append(block[['load_kw','wind_kw','pv_kw']].to_numpy(dtype=float).reshape(365,24,3))
    hist=np.stack(arrays)
    load_y_d_h,wind_y_d_h,solar_y_d_h=(hist[:,:,:,i] for i in range(3))
    cfg=Build8760Config(start_time=f'{year}-01-01 00:00:00',random_seed=seed,make_plots=False,solar_zero_before_hour=solar_start,solar_zero_after_hour=solar_end)
    rng=np.random.default_rng(cfg.random_seed)
    month_doy=core._month_vector_365()
    n_years, n_days, n_hours = load_y_d_h.shape
    if n_days != 365 or n_hours != 24:
        raise ValueError(f"Expected [years, 365, 24], got {load_y_d_h.shape}")

    # [years, days, hours, channels] -> [hist_days, 24, 3]
    hist_profiles = np.stack([load_y_d_h, wind_y_d_h, solar_y_d_h], axis=-1).reshape(-1, 24, 3)
    hist_month = np.tile(month_doy, n_years)
    hist_year_idx = np.repeat(np.arange(n_years), n_days)
    hist_doy = np.tile(np.arange(n_days), n_years)

    feat = core._daily_features(hist_profiles)
    feat_z = core._zscore(feat)
    state_flat, state_centers = core._kmeans_numpy(
        feat_z,
        n_clusters=cfg.n_states,
        n_init=cfg.kmeans_n_init,
        max_iter=cfg.kmeans_max_iter,
        random_seed=cfg.random_seed,
    )
    state_yd = state_flat.reshape(n_years, n_days)

    month_freq = core._build_month_freq(hist_month, state_flat, cfg.n_states)
    month_trans = core._build_month_transition(month_doy, state_yd, month_freq, cfg.n_states)

    gen_state = core._sample_state_path(month_doy, month_freq, month_trans, cfg.transition_weight, rng)
    chosen_hist_idx = core._pick_profile_indices(
        day_profiles=hist_profiles,
        month_flat=hist_month,
        state_flat=state_flat,
        gen_month=month_doy,
        gen_state=gen_state,
        top_k=cfg.continuity_top_k,
        temp=cfg.continuity_temp,
        shape_score_weight=cfg.shape_score_weight,
        shape_weight_p95=cfg.shape_weight_p95,
        shape_weight_p05=cfg.shape_weight_p05,
        shape_weight_ramp_std=cfg.shape_weight_ramp_std,
        rng=rng,
    )

    selected_daily = hist_profiles[chosen_hist_idx]
    hourly_raw = selected_daily.reshape(365 * 24, 3)
    hist_hourly = np.stack([load_y_d_h, wind_y_d_h, solar_y_d_h], axis=-1).reshape(n_years, 365 * 24, 3)
    boundary = np.arange(1, 365) * 24
    hist_jump = np.linalg.norm(hist_hourly[:, boundary, :] - hist_hourly[:, boundary - 1, :], axis=2).reshape(-1)

    hourly_rebalanced, wind_month_scales = core._rebalance_wind_monthly(
        hourly=hourly_raw,
        hist_wind_hourly=hist_hourly[:, :, 1],
        month_doy=month_doy,
        strength=cfg.wind_monthly_rebalance_strength,
        clip_min=cfg.wind_scale_clip_min,
        clip_max=cfg.wind_scale_clip_max,
    )
    hourly_rebalanced, solar_month_scales = core._rebalance_solar_monthly(
        hourly=hourly_rebalanced,
        hist_solar_hourly=hist_hourly[:, :, 2],
        month_doy=month_doy,
        strength=cfg.solar_monthly_rebalance_strength,
        clip_min=cfg.solar_scale_clip_min,
        clip_max=cfg.solar_scale_clip_max,
    )
    hourly_rebalanced, net_load_month_scales, net_wind_month_scales = core._rebalance_netload_monthly_load_wind(
        hourly=hourly_rebalanced,
        hist_hourly=hist_hourly,
        month_doy=month_doy,
        strength=cfg.net_monthly_rebalance_strength,
        weight_component=cfg.net_rebalance_weight_component,
        weight_net=cfg.net_rebalance_weight_net,
        weight_reg=cfg.net_rebalance_weight_reg,
        load_clip_min=cfg.net_load_scale_clip_min,
        load_clip_max=cfg.net_load_scale_clip_max,
        wind_clip_min=cfg.net_wind_scale_clip_min,
        wind_clip_max=cfg.net_wind_scale_clip_max,
    )
    hourly_rebalanced, qmap_abs_shift = core._monthly_quantile_mapping(
        hourly=hourly_rebalanced,
        hist_hourly=hist_hourly,
        month_doy=month_doy,
        strength=cfg.monthly_qmap_strength,
        load_mult=cfg.monthly_qmap_load_mult,
        wind_mult=cfg.monthly_qmap_wind_mult,
        solar_mult=cfg.monthly_qmap_solar_mult,
        preserve_month_sum=cfg.monthly_qmap_preserve_month_sum,
        low_q=cfg.monthly_qmap_low_q,
        high_q=cfg.monthly_qmap_high_q,
    )
    hourly = core._smooth_day_boundaries(
        hourly_rebalanced,
        cfg.smooth_hours,
        hist_boundary_jumps=hist_jump,
        target_quantile=cfg.boundary_target_quantile,
        smooth_strength=cfg.boundary_smooth_strength,
    )
    hourly = core._enforce_solar_night_zero(hourly, cfg)

    generated=pd.DataFrame(hourly,columns=['load_kw','wind_kw','pv_kw'])
    generated.insert(0,'timestamp',pd.date_range(cfg.start_time,periods=8760,freq='h'))
    evidence=dict(config=asdict(cfg),historical_years=years,training_hours=int(hist.size//3),removed_leap_hours=removed,
        input_role='historical_sequence',output_role='generated_regular',
        month_state_frequency=month_freq.tolist(),month_state_transition=month_trans.tolist(),
        state_centers=state_centers.tolist(),historical_state=state_flat.tolist(),generated_state=gen_state.tolist(),
        selected_historical_days=[dict(year=years[int(i)//365],day=int(i)%365+1) for i in chosen_hist_idx],
        monthly_adjustments=dict(wind=wind_month_scales.tolist(),solar=solar_month_scales.tolist(),net_load=net_load_month_scales.tolist(),net_wind=net_wind_month_scales.tolist(),quantile_mean_absolute_shift=np.asarray(qmap_abs_shift).tolist()))
    return generated,evidence
