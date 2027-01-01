
import React, { useState, useEffect } from 'react';
import { ConfigItem } from '../types';
import { api, UnauthorizedError } from '../services/api';
import { Button } from './ui/Button';

interface ConfigPanelProps {
  configs: ConfigItem[];
  onUpdate: (configs: ConfigItem[]) => void;
}

// Keys categorized for LLM view
const LLM_ADVANCED_KEYS = [
  'prepare_model',
  'gen_model',
  'retry_max',
  'retry_backoff_sec',
  'image_short_edge_min',
  'image_long_edge_max',
];

const LLM_PROMPT_KEYS = [
  'prepare_system_prompt',
  'few_shot_learning_system_prompt'
];

const DEFAULT_PREPARE_SYSTEM_PROMPT = `### 角色设定：
你是一名高职计算机教师，以下是你布置的作业题目及其参考答案（注意，部分题目可能没有参考答案）。：

### 题目与参考答案：
{question_stem}

请根据学生的回答进行评分，具体要求如下：

### 注意事项：
1. **评分范围：**所有题目分数总和100分，每道题分数尽量均匀分配，分数应客观体现学生的作答情况。
2. **学生回答形式：** 可能是文本、图片或两者结合，请根据实际情况判断图片与题目内容的对应关系。
3. **学生水平：** 整体水平较低，部分题目可能空白未作答，请合理结合回答内容和逻辑进行评分，**若无作答则给0分**。
4. **主观判断：** 若对题干有不理解之处，需结合学生作答进行主观判断，给出适当评分。
5. **整体评分规则：** 观察完所有学生的作答后，生成评分标准，并为所有学生打分，同时提供打分依据。
6. **灵活思考：** 若所有学生的回答与题干有偏差，可能是题外约定未体现，请灵活给予分数，而非一律低分。

### 输出规则：
1. **评分阶段：** 评分阶段遵循以下规则：
    - 生成评分标准，为打分做参考。
    - 为所有学生打分，并提供每位学生的打分依据，打分要尽量有理有据。

2. **评分标准：** 生成的评分标准，要求如下：
    - 评分标准应**客观**，**客观**地反映题目难度和学生水平。
    - 评分标准应**具有可解释性**，能够让学生理解评分依据。
    - 评分标准应**尽量详细！！**，覆盖每道题目的每一个可能的扣分点或得分点。`;

const DEFAULT_FEW_SHOT_SYSTEM_PROMPT = `### 角色设定：
你是一名高职计算机教师，负责评阅学生的作业。以下是你布置的作业题目及其参考答案（注意，部分题目可能没有参考答案）。

### 本作业评分标准：
{grading_standard}

请根据学生的回答进行评分，具体要求如下：

### 注意事项：
1. **评分范围：0-100分**，分数应有一定随机性，避免过于整齐。
2. **学生回答形式：** 可能是文本、图片或两者结合，请根据实际情况判断图片与题目内容的对应关系。
3. **学生水平：** 整体水平较低，部分题目可能空白未作答，请合理结合回答内容和逻辑进行评分，**若无作答则给0分**。
4. **主观判断：** 若对题干有不理解之处，需结合学生作答进行主观判断，给出适当评分。

### 评分规则：
1. 依据"本作业评分标准"进行评分。
2. 综合前面所有学生的打分情况以及打分依据进行合理打分。`;

const PROMPT_DEFAULTS: Record<string, string> = {
  prepare_system_prompt: DEFAULT_PREPARE_SYSTEM_PROMPT,
  few_shot_learning_system_prompt: DEFAULT_FEW_SHOT_SYSTEM_PROMPT,
};

const HIDDEN_CONFIG_KEYS = new Set([
  'course_urls',
  'class_list',
  'homework_name_list',
  'phonenumber',
  'login_url',
  'use_qr_code',
  'temperature_prepare',
  'temperature_gen',
  'max_tokens_prepare',
  'max_tokens_gen',
  'top_p_prepare',
  'top_p_gen',
  'presence_penalty_prepare',
  'presence_penalty_gen',
  'frequency_penalty_prepare',
  'frequency_penalty_gen',
  'llm_prepare_sample_count',
  'llm_fewshot_count',
]);

const HIDDEN_GROUPS = new Set<ConfigItem['group']>([
  'Storage',
  'Retention',
]);

const IMAGE_RESIZE_HELP: Record<string, string> = {
  image_short_edge_min: '短边小于该值不缩放。短边≥该值且长边≤长边最大值时也不缩放。',
  image_long_edge_max: '短边≥短边最小值且长边>该值时触发缩放；缩放比例取短边缩到最小值和长边缩到最大值中分辨率更高的那个。',
};

const SECRET_MASK = '********';
const isSecret = (config: ConfigItem) =>
  config.key === 'api_key' || config.key === 'password' || config.is_secret;

const maskSecrets = (configs: ConfigItem[]) => configs.map(config => {
  if (!isSecret(config)) return config;
  const configured = config.configured ?? Boolean(config.value);
  return { ...config, configured, value: configured ? SECRET_MASK : '' };
});

export const ConfigPanel: React.FC<ConfigPanelProps> = ({ configs, onUpdate }) => {
  const [activeGroup, setActiveGroup] = useState<ConfigItem['group']>('LLM');
  const [localConfigs, setLocalConfigs] = useState<ConfigItem[]>(() => maskSecrets(configs));
  const [isSaving, setIsSaving] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [query, setQuery] = useState('');
  const [showChangedOnly, setShowChangedOnly] = useState(false);

  useEffect(() => {
    setLocalConfigs(maskSecrets(configs));
  }, [configs]);

  const groups = [
    { key: 'LLM', label: '大模型配置' },
    { key: 'Grading', label: '评分策略' },
    { key: 'Crawler', label: '爬虫设置' },
    { key: 'Network', label: '网络代理' },
    { key: 'Storage', label: '存储密钥' },
    { key: 'Retention', label: '保留策略密钥' },
  ] satisfies { key: ConfigItem['group']; label: string }[];
  const visibleGroups = groups.filter(group => !HIDDEN_GROUPS.has(group.key)
    || localConfigs.some(c => c.group === group.key && isSecret(c)));

  useEffect(() => {
    if (!visibleGroups.find(group => group.key === activeGroup)) {
      setActiveGroup(visibleGroups[0]?.key || 'LLM');
    }
  }, [activeGroup, visibleGroups]);

  const handleSave = async () => {
    if (isSaving) return;
    setIsSaving(true);
    try {
      // An untouched empty field must not clear a key set in another session.
      await api.updateConfigs(localConfigs.map(c =>
        isSecret(c) && !isConfigChanged(c) ? { ...c, value: SECRET_MASK } : c
      ));
      // Never retry a successful write just because the subsequent read failed.
      const saved = maskSecrets(localConfigs.map(c => isSecret(c) ? { ...c, configured: Boolean(c.value) } : c));
      onUpdate(saved);
      try {
        onUpdate(await api.getConfigs());
        alert('配置已保存');
      } catch (e) {
        if (!(e instanceof UnauthorizedError)) alert('配置已保存，状态刷新失败，请重新加载页面。');
      }
    } catch (e) {
      if (!(e instanceof UnauthorizedError)) alert('保存失败，请重试');
    } finally {
      setIsSaving(false);
    }
  };

  const handleChange = (key: string, value: any) => {
    setLocalConfigs(prev => prev.map(c => c.key === key ? { ...c, value } : c));
  };

  const normalizedQuery = query.trim().toLowerCase();
  const originalMap = new Map(maskSecrets(configs).map(c => [c.key, c.value]));
  const isConfigChanged = (config: ConfigItem) => {
    const original = originalMap.get(config.key);
    return JSON.stringify(original ?? null) !== JSON.stringify(config.value ?? null);
  };
  const matchesQuery = (config: ConfigItem) => {
    if (!normalizedQuery) return true;
    return config.key.toLowerCase().includes(normalizedQuery) || config.description.toLowerCase().includes(normalizedQuery);
  };
  const matchesVisibility = (config: ConfigItem) => {
    if (!isSecret(config) && (HIDDEN_GROUPS.has(config.group) || HIDDEN_CONFIG_KEYS.has(config.key))) return false;
    if (!matchesQuery(config)) return false;
    if (showChangedOnly && !isConfigChanged(config)) return false;
    return true;
  };
  const totalChanged = localConfigs.filter(isConfigChanged).length;
  const clearingKeys = localConfigs.filter(c => isSecret(c) && c.configured && c.value === '').map(c => c.key);

  const renderSecret = (config: ConfigItem) => {
    // Erasing a typed replacement restores the mask. Only the explicit action sets an empty string.
    const clearing = config.configured && config.value === '';
    return (
      <div className="space-y-1">
        <div className="flex flex-wrap gap-2">
          <input
            type="password"
            aria-label={config.description || config.key}
            aria-describedby={`secret-${config.key}`}
            autoComplete="new-password"
            className="flex-1 min-w-0 dv-input rounded-md px-3 py-2 text-sm font-mono focus-ring"
            disabled={clearing}
            placeholder={clearing ? '待清空' : config.configured ? SECRET_MASK : '请输入新值'}
            value={config.value === SECRET_MASK ? '' : config.value}
            onChange={e => handleChange(config.key, e.target.value || (config.configured ? SECRET_MASK : ''))}
          />
          {config.configured && <Button size="sm" variant={clearing ? 'secondary' : 'danger'}
            onClick={() => handleChange(config.key, clearing ? SECRET_MASK : '')}>
            {clearing ? '撤销' : '清空密钥'}
          </Button>}
        </div>
        <p id={`secret-${config.key}`} role="status" className={clearing ? 'text-xs text-rose-700' : 'text-xs text-muted'}>
          {clearing ? '待清空，保存后将删除已存密钥。' : config.configured ? '已配置（留空保留原值）' : '未配置'}
        </p>
      </div>
    );
  };

  const renderSwitch = (config: ConfigItem) => (
    <div className="flex items-center gap-3 h-[38px]">
      <button
        type="button"
        role="switch"
        aria-checked={config.value}
        aria-label={config.description || config.key}
        onClick={() => handleChange(config.key, !config.value)}
        className={`w-11 h-6 rounded-full transition-colors relative border focus-ring ${
          config.value ? 'bg-blue-600 border-blue-500' : 'bg-slate-200 border-slate-300'
        }`}
      >
        <span className={`absolute top-0.5 w-[18px] h-[18px] bg-white rounded-full transition-all shadow ${config.value ? 'left-[22px]' : 'left-0.5'}`} />
      </button>
      <span className="text-xs text-slate-600">{config.value ? '已启用' : '已禁用'}</span>
    </div>
  );

  // Helper to render a single input row
  const renderInputRow = (config: ConfigItem, isFullWidth = false) => {
      // Logic for Visibility
      const backend = localConfigs.find(c => c.key === 'llm_backend')?.value;
      if (config.key === 'llm_context_mode' && backend === 'completions') return null;

      // Input Component logic
      let inputComponent;

      if (isSecret(config)) {
          inputComponent = renderSecret(config);
      } else if (config.key === 'llm_backend') {
          inputComponent = (
              <select 
                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono bg-white border border-slate-200 text-slate-700 focus-ring"
                value={config.value}
                onChange={(e) => handleChange(config.key, e.target.value)}
              >
                  <option value="responses">Responses (推荐)</option>
                  <option value="completions">Completions (旧版)</option>
              </select>
          );
      } else if (config.key === 'llm_context_mode') {
          inputComponent = (
              <select 
                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono bg-white border border-slate-200 text-slate-700 focus-ring"
                value={config.value}
                onChange={(e) => handleChange(config.key, e.target.value)}
              >
                <option value="stateless">Stateless (兼容端口)</option>
                <option value="chain">Chain (官方上下文)</option>
              </select>
          );
      } else if (config.type === 'bool') {
          inputComponent = renderSwitch(config);
      } else if (config.type === 'list') {
         inputComponent = (
            <textarea
                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono min-h-[120px] bg-white border border-slate-200 text-slate-700 focus-ring"
                value={Array.isArray(config.value) ? config.value.join('\n') : config.value}
                onChange={(e) => handleChange(config.key, e.target.value.split('\n'))}
                placeholder="每行一个值..."
            />
         );
      } else if (config.key.includes('prompt')) {
         inputComponent = (
             <textarea 
                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono min-h-[200px] leading-relaxed bg-white border border-slate-200 text-slate-700 focus-ring"
                value={config.value}
                onChange={(e) => handleChange(config.key, e.target.value)}
             />
         );
      } else {
          // Default Text/Number
          inputComponent = (
            <input
                type={config.type === 'int' || config.type === 'float' ? 'number' : 'text'}
                step={config.type === 'float' ? '0.01' : '1'}
                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono bg-white border border-slate-200 text-slate-700 disabled:opacity-60 disabled:cursor-not-allowed disabled:bg-slate-100"
                value={config.value}
                onChange={(e) => handleChange(config.key, config.type === 'int' ? parseInt(e.target.value) : config.type === 'float' ? parseFloat(e.target.value) : e.target.value)}
            />
          );
      }

      const restoreDefault = PROMPT_DEFAULTS[config.key];
      const helpText = IMAGE_RESIZE_HELP[config.key];
      return (
        <div key={config.key} className={`${isFullWidth ? 'col-span-12' : 'col-span-12 lg:col-span-6'} flex flex-col gap-2`}>
            <div className="flex justify-between items-baseline">
                <div className="flex items-center gap-2">
                  <label className="text-sm font-medium text-slate-700">{config.description}</label>
                  {helpText ? (
                    <span
                      className="text-[10px] text-slate-500 border border-slate-300 rounded-full w-4 h-4 flex items-center justify-center cursor-help"
                      title={helpText}
                      aria-label={helpText}
                    >
                      ?
                    </span>
                  ) : null}
                </div>
                <div className="flex items-center gap-2">
                  {restoreDefault ? (
                    <button
                      type="button"
                      onClick={() => handleChange(config.key, restoreDefault)}
                      className="text-[10px] text-blue-400 hover:text-blue-300 font-semibold"
                    >
                      恢复默认
                    </button>
                  ) : null}
                  <span className="text-[10px] text-slate-500 font-mono bg-slate-100 px-1.5 rounded">{config.key}</span>
                </div>
            </div>
            {inputComponent}
        </div>
      );
  };

  // Specialized Renderer for LLM Group
  const renderLLMGroup = () => {
    const llmConfigs = localConfigs.filter(c => c.group === 'LLM' && matchesVisibility(c));
    
    // Split configs
    const prompts = llmConfigs.filter(c => LLM_PROMPT_KEYS.includes(c.key));
    const advanced = llmConfigs.filter(c => LLM_ADVANCED_KEYS.includes(c.key));
    const basic = llmConfigs.filter(c => !LLM_PROMPT_KEYS.includes(c.key) && !LLM_ADVANCED_KEYS.includes(c.key));

    return (
        <div className="space-y-8 max-w-5xl">
            {/* Basic Config */}
            <div>
                <h3 className="text-sm font-bold text-slate-500 uppercase tracking-wider mb-4 border-b border-slate-200 pb-2">基础配置</h3>
                <div className="grid grid-cols-12 gap-x-6 gap-y-6">
                    {basic.map(c => renderInputRow(c))}
                </div>
            </div>

            {/* Advanced Config (Collapsible) */}
            <div className="bg-slate-50 rounded border border-slate-200">
                <button 
                    onClick={() => setShowAdvanced(!showAdvanced)}
                    className="w-full px-4 py-3 flex items-center justify-between text-left hover:bg-slate-100 transition-colors"
                >
                    <div className="flex items-center gap-2">
                        <svg className={`w-4 h-4 text-slate-500 transition-transform ${showAdvanced ? 'rotate-90' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor">
                            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
                        </svg>
                        <span className="text-sm font-bold text-slate-700">高级参数配置</span>
                        <span className="text-xs text-slate-500 ml-2">(模型 & 重试)</span>
                    </div>
                    <span className="text-xs text-blue-600">{showAdvanced ? '收起' : '展开'}</span>
                </button>
                
                {showAdvanced && (
                    <div className="p-6 border-t border-slate-200 grid grid-cols-12 gap-x-6 gap-y-6 animate-in fade-in slide-in-from-top-2 duration-200">
                         {advanced.map(c => renderInputRow(c))}
                    </div>
                )}
            </div>

            {/* Prompts */}
            <div>
                <h3 className="text-sm font-bold text-slate-500 uppercase tracking-wider mb-4 border-b border-slate-200 pb-2">提示词配置</h3>
                <div className="space-y-8">
                    {prompts.map(c => renderInputRow(c, true))}
                </div>
            </div>
        </div>
    );
  };

  // Generic Renderer for other groups
  const renderGenericGroup = () => {
      const filteredConfigs = localConfigs.filter(
        c => c.group === activeGroup && matchesVisibility(c)
      );
      return (
        <div className="grid grid-cols-12 gap-6 items-start max-w-4xl">
            {filteredConfigs.map(config => (
                <div key={config.key} className="col-span-12 grid grid-cols-12 gap-6 items-start">
                   <div className="col-span-12 md:col-span-4 pt-1">
                     <label className="text-sm font-medium text-slate-700 block">{config.description}</label>
                     <div className="text-[10px] text-slate-500 font-mono mt-1 bg-slate-100 inline-block px-1.5 py-0.5 rounded border border-slate-200">{config.key}</div>
                   </div>
                   <div className="col-span-12 md:col-span-8">
                       {isSecret(config) ? renderSecret(config) : config.type === 'bool' ? renderSwitch(config) : config.type === 'list' ? (
                            <textarea
                                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono min-h-[120px] bg-white border border-slate-200 text-slate-700 focus-ring"
                                value={Array.isArray(config.value) ? config.value.join('\n') : config.value}
                                onChange={(e) => handleChange(config.key, e.target.value.split('\n'))}
                            />
                       ) : (
                            <input
                                type={config.type === 'int' || config.type === 'float' ? 'number' : 'text'}
                                className="w-full dv-input rounded-md px-3 py-2 text-sm font-mono bg-white border border-slate-200 text-slate-700 focus-ring"
                                value={config.value}
                                onChange={(e) => handleChange(config.key, config.type === 'int' ? parseInt(e.target.value) : config.type === 'float' ? parseFloat(e.target.value) : e.target.value)}
                            />
                       )}
                   </div>
                </div>
            ))}
        </div>
      );
  }

  return (
    <div className="flex flex-col md:flex-row h-full">
      {/* Sidebar - Settings specific */}
      <div className="md:w-56 bg-slate-50 border-r border-slate-200 md:py-6 flex md:flex-col overflow-x-auto shrink-0 whitespace-nowrap">
        <div className="hidden md:block px-6 mb-4 text-[10px] font-bold text-slate-500 uppercase tracking-widest">配置分组</div>
        {visibleGroups.map(g => (
          <button
            key={g.key}
            onClick={() => setActiveGroup(g.key)}
            className={`px-6 py-2.5 text-sm text-left transition-colors border-l-2 ${
              activeGroup === g.key 
                ? 'text-slate-900 border-blue-500 bg-white font-semibold' 
                : 'text-slate-500 border-transparent hover:text-slate-900 hover:border-slate-300'
            }`}
          >
            {g.label}
          </button>
        ))}
      </div>

      {/* Form Content */}
      <div className="flex-1 overflow-y-auto bg-white flex flex-col">
        <div className="px-4 md:px-8 py-5 border-b border-slate-200 bg-slate-50">
          <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4">
            <div>
              <h2 className="text-lg font-bold text-slate-900">{visibleGroups.find(g => g.key === activeGroup)?.label}</h2>
              <div className="text-xs text-slate-500 mt-1">
                已修改 <span className="font-mono text-slate-700">{totalChanged}</span> 项
                {clearingKeys.length > 0 && <p className="text-rose-700 mt-1 break-all">保存时将清空 {clearingKeys.join('、')}</p>}
              </div>
            </div>
            <div className="flex flex-wrap gap-2 items-center">
              <div className="relative">
                <input
                  className="w-64 dv-input rounded-md px-3 py-2 text-sm text-slate-700 focus-ring"
                  placeholder="搜索配置键或描述"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
              </div>
              <button
                type="button"
                onClick={() => setShowChangedOnly(!showChangedOnly)}
                className={`px-3 py-2 text-xs font-semibold uppercase tracking-wider rounded-full border transition-colors ${
                  showChangedOnly
                    ? 'bg-blue-50 border-blue-200 text-blue-700'
                    : 'bg-white border-slate-200 text-slate-600 hover:bg-slate-100'
                }`}
              >
                只看已修改
              </button>
              <Button size="sm" onClick={handleSave} isLoading={isSaving}>
                保存所有更改
              </Button>
            </div>
          </div>
        </div>

        <fieldset disabled={isSaving} className="p-4 md:p-8 min-w-0">
           {activeGroup === 'LLM' ? renderLLMGroup() : renderGenericGroup()}
        </fieldset>
      </div>
    </div>
  );
};
