"""Topic 1 scenario definitions transcribed from the supplied PPT, slides 14/15/19."""
import copy

SOURCE = {
    'document': '终稿末端保供型局域电力系统优化构建关键技术与示范-中期督导PPT-20260727.pptx',
    'sha256': '65f3d385bb42d9bf358a0a2fb1ec71ebbb9bfdcb24ab81cb89c651551f93a59b',
    'classification_pages': [14, 15], 'target_pages': [19],
    'standard_reference': 'PPT第14页引用DL/T 5630-2021；本库按PPT摘录，不另行推断标准条文',
}
REGIONAL = {
    '西部': {'features': '高海拔、荒漠、山区；负荷分散，居民及生产用电波动较大',
           'hazards': ['冰雪', '覆冰'], 'basic_examples': ['边防哨所', '边境监控'],
           'residential_examples': ['居民采暖', '供水'], 'hours': 72,
           'residential_ratio': .6, 'priorities': [.85, .73, .63],
           'residential_focus': '采暖60%功率；居民采暖、供水', 'general_policy': '可中断、大幅削减'},
    '东部': {'features': '沿海或经济活动较集中区域；重要负荷多，灌溉与采暖季节性明显',
           'hazards': ['台风', '洪涝'], 'basic_examples': ['灾害预警基站', '淡水泵'],
           'residential_examples': ['居民供水', '空调'], 'hours': 48,
           'residential_ratio': .8, 'priorities': [.82, .67, .58],
           'residential_focus': '供水80%功率；居民供水、空调', 'general_policy': '可中断、灾后恢复'},
    '中部': {'features': '内陆平原、丘陵及工农业并存区域；负荷集中，夏季空调及排涝负荷突出',
           'hazards': ['暴雨', '内涝'], 'basic_examples': ['工业安全设施'],
           'residential_examples': ['居民供暖', '供水'], 'hours': 48,
           'residential_ratio': .8, 'priorities': [.78, .66, .57],
           'residential_focus': '排水80%功率；居民供暖、供水', 'general_policy': '可中断、有序用电'},
}
SCALE = {
    '县域级': ('外部供电通道或上级电源断联，多乡镇可能同时失电', '大范围持续保供'),
    '乡镇级': ('主供线路断联，一个或多个乡镇局部孤立', '本地源储支撑'),
    '村级': ('主干线、分支线停运，局部受影响且备用路径不足', '民生负荷保障'),
}
SEVERITY = {
    20: '局部设备故障，部分转供可用；常态防灾及短中期应急保供',
    50: '多设备并发故障，外部供电长时中断、恢复受限；长时间极端保供',
}

def catalog(regional_targets):
    rows = []
    for kind in ('县域级', '乡镇级', '村级'):
        for region in (('西部',) if kind == '县域级' else ('东部', '中部', '西部')):
            for period in ((20,) if kind == '村级' else (20, 50)):
                reg = REGIONAL[region]
                targets = copy.deepcopy(regional_targets(region))
                for i, t in enumerate(targets):
                    t['priority_score_reference'] = reg['priorities'][i]
                    t['target_source'] = 'PPT第19页区域分类目标，须由工程明确采用'
                    if i == 0:
                        t['examples'] = reg['basic_examples'];t['power_scope'] = '二级以上负荷，100%功率'
                    elif i == 1:
                        t['examples'] = reg['residential_examples'];t['power_scope'] = reg['residential_focus']
                    else:
                        t['examples'] = ['一般工商业'];t['power_scope'] = reg['general_policy']
                rows.append({
                    'id': f'{kind}-{region}-{period}', 'kind': kind, 'region': region,
                    'return_period_years': period, 'name': f'{region}{kind}·{period}年一遇',
                    'catalog_number': f'T1-{len(rows)+1:02d}', 'targets': copy.deepcopy(regional_targets(region)), 'target_details': targets,
                    'hazard_examples': reg['hazards'], 'regional_features': reg['features'],
                    'impact_scope': SCALE[kind][0], 'analysis_focus': SCALE[kind][1],
                    'disaster_impact': SEVERITY[period],
                    'calibrated': False, 'probability': None,
                    'provenance': '课题1中期PPT第14—15页分类、第19页保供目标',
                    'source_reference': copy.deepcopy(SOURCE), 'catalog_version': 'topic1.ppt.20260727.v1',
                    'definition_status': '内置典型场景定义',
                    'required_configuration': ['工程适用地域及影响范围', '实际灾害类型与强度依据',
                        '连续36小时源荷及来源', '实际网架的故障/恢复条件', '保供目标与48/72小时时域衔接',
                        '灾害概率来源与抽样许可'],
                    'time_scope': f'源荷模板36小时；{region}基本保障目标≥{reg["hours"]}小时，须另行提供完整时域，不重复末行延长',
                })
    return rows
