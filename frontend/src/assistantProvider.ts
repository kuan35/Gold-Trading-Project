export type AssistantConfiguration={configured:boolean;enabled:boolean;model:string;provider?:string;provider_label?:string;reason?:string;supports_vision?:boolean;model_options?:string[];effort_options?:string[];default_effort?:string;models?:{id:string;label:string;efforts:string[];default_effort:string}[]};
export const isModelAnalysis=(provider:string)=>['groq_market_analysis','claude_market_analysis','codex_market_analysis'].includes(provider);
export const analysisLabel=(provider:string)=>provider==='codex_market_analysis'?'Codex':provider==='claude_market_analysis'?'Claude Code':provider==='groq_market_analysis'?'Groq':'程式解讀';
export function setupHint(status:AssistantConfiguration|null):string{
 if(!status)return '尚未取得模型設定，請確認本機服務後重新檢查。';
 if(status.provider==='program')return '使用程式盤面與案例摘要，不呼叫外部模型。';
 if(status.provider==='codex'){
  if(status.reason==='cli_upgrade_required')return 'Codex CLI版本缺少必要隔離功能，請先更新官方CLI再重新檢查。';
  if(status.reason==='authentication_required')return 'Codex 尚未登入。請在本機終端執行 codex login，再重新檢查。';
  if(!status.configured)return 'Codex尚未就緒，請確認官方CLI已安裝，並執行 codex login。模型清單依個人帳戶提供。';
 }
 if(status.reason==='authentication_required')return 'Claude Code 尚未登入。請在本機終端執行 claude auth login，再重新檢查。';
 if(status.reason==='cli_not_installed')return '找不到官方 Claude Code，請先安裝並完成登入。';
 if(status.reason==='cli_probe_failed')return '無法確認 Claude Code 狀態，請在終端檢查版本與登入。';
 if(!status.configured)return '模型尚未設定；仍可使用程式盤面與案例摘要。';
 if(!status.enabled)return '模型已設定但未啟用，請使用對應的本機啟動方式。';
 return `${status.provider_label??'語言模型'} 已就緒。送出問題時會使用所選模型解讀去識別摘要。`;
}
const AGAIN='可以再問一次。';
// Plain words for why a program summary replaced the AI answer; numbers stay program-checked.
const FALLBACK_REASONS:Record<string,string>={
 invalid_response:`AI 這次的回覆格式不對，系統讀不懂，所以改用程式整理的摘要。${AGAIN}`,
 invalid_grounding:`AI 這次的回覆沒有通過資料核對，為了避免寫錯，改用程式整理的摘要。${AGAIN}`,
 unverified_claim:'AI 這次的回覆提到沒有資料支持的比例或數字，為了避免寫錯，改用程式整理的摘要。',
 busy:'AI 正在處理另一個分析，這次先用程式整理的摘要。等它跑完再問一次即可。',
 timeout:`AI 太久沒有回應，這次先用程式整理的摘要。${AGAIN}`,
 truncated:'AI 的回覆太長被截斷，這次先用程式整理的摘要。可以問得更具體一點再試。',
 authentication_failed:'AI 需要重新登入（例如 Claude Code 登入過期），這次先用程式整理的摘要。',
 expired_key:'AI 的金鑰已過期，這次先用程式整理的摘要。請更新金鑰。',
 rate_limited:'AI 的使用額度暫時用完，或短時間內問太多次，這次先用程式整理的摘要。稍後再試。',
 cli_unavailable:'AI 程式（Claude Code）沒有啟動成功，這次先用程式整理的摘要。',
 cli_not_installed:'找不到 Claude Code，這次先用程式整理的摘要。安裝並登入後就能使用。',
 invalid_configuration:'AI 的模型設定有誤，這次先用程式整理的摘要。請檢查助手設定。',
};
const NOT_A_FAILURE=['ok','partial_grounding','not_requested','disabled','market_unavailable','read_only'];
// Which data check rejected the AI answer; replies vary, so asking again often passes.
const CHECK_REASONS:Record<string,string>={
 'invented number':`AI 這次的回覆寫了程式沒有提供的數字，為了避免寫錯，改用程式整理的摘要。${AGAIN}`,
 'unverified claim':`AI 這次的回覆用了沒有資料支持的說法（例如勝率、保證會漲跌），改用程式整理的摘要。${AGAIN}`,
 'unknown value':`AI 這次引用了不存在的資料，改用程式整理的摘要。${AGAIN}`,
 'invalid references':`AI 這次引用了不存在的資料，改用程式整理的摘要。${AGAIN}`,
 'no grounded narrative':`AI 這次每一段都沒有對上程式提供的資料，改用程式整理的摘要。${AGAIN}`,
 'too long':`AI 這次的回覆太長，超過畫面上限，改用程式整理的摘要。${AGAIN}`,
 'invalid model sections':`AI 這次的回覆段落格式不對（例如分了太多段），改用程式整理的摘要。${AGAIN}`,
};
export function fallbackNotice(reply:{provider:string;llm_status:string;grounding_failure_code?:string|null}):string|null{
 if(isModelAnalysis(reply.provider)||NOT_A_FAILURE.includes(reply.llm_status))return null;
 if(reply.llm_status==='invalid_grounding'&&reply.grounding_failure_code&&CHECK_REASONS[reply.grounding_failure_code])return CHECK_REASONS[reply.grounding_failure_code];
 return FALLBACK_REASONS[reply.llm_status]??`AI 這次沒有給出可用的回答，先用程式整理的摘要。${AGAIN}`;
}
