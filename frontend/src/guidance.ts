/** 面向界面的系统说明；不修改归档原文、数据字段或用户输入。 */
export function guidance(value:unknown):string {
 return String(value??'')
 .replace(/课题\s*[一二三四1234]\s*/g,'')
 .replace(/(?:完整中期|中期督导|完整65页四课题中期)?PPT第?[\d、—–至到\-]+页/g,'参考分类')
 .replace(/PPT/g,'参考资料')
 .replace(/已接通/g,'可使用').replace(/待接入|尚未接入/g,'暂不可计算')
 .replace(/研究代码|原始代码/g,'计算方法')
 .replace(/动态方程、训练权重及验证数据按用户要求继续留空/g,'请补充动态模型、模型权重及验证数据')
 .replace(/不代表可行性或算法验收通过/g,'请查看可行性与校核结果');
}
