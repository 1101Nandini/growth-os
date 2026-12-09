export interface ClientSummary {
  id: string;
  name: string;
  slug: string;
  industry: string | null;
  timezone: string;
  autonomy_policy: 'autopilot' | 'review_by_exception' | 'full_review';
  monthly_budget_usd: string;
  status: string;
  is_demo: boolean;
  logo_url: string | null;
  primary_color: string;
  accent_color: string;
  pending_approvals: number;
  active_runs: number;
  monthly_spend_usd: string;
  published_assets: number;
  hot_leads: number;
}

export interface BrandKit {
  id: string;
  client_id: string;
  logo_url: string;
  primary_color: string;
  secondary_color: string;
  accent_color: string;
  font_family: string;
  tagline: string | null;
  handles: Record<string, string>;
  founder_name: string | null;
  founder_title: string | null;
  founder_bio: string | null;
}

export interface BrandProfile {
  id: string;
  version: number;
  voice_rules: string[];
  tone: string;
  banned_words: string[];
  banned_claims: string[];
  icp: Record<string, unknown>;
  offer: string | null;
  positioning: string | null;
  proof_points: string[];
  content_pillars: string[];
  is_active: boolean;
  change_reason: string | null;
  created_at: string;
}

export interface BrandRuleProposal {
  id: string;
  rule_text: string;
  category: string;
  status: string;
  applied_profile_version: number | null;
  created_at: string;
}

export interface AssetVersion {
  id: string;
  version: number;
  hook_variants: string[];
  selected_hook: string | null;
  body: string;
  call_to_action: string | null;
  hashtags: string[];
  parent_version_id: string | null;
  feedback_id: string | null;
  created_by: string;
  prompt_version: string;
  deterministic_checks: {
    passed?: boolean;
    has_critical?: boolean;
    issues?: Array<{ code: string; severity: string; message: string }>;
  };
  quality_scores: {
    score?: number;
    factuality?: number;
    voice_match?: number;
    audience_relevance?: number;
    risk_level?: string;
    recommendation?: string;
    issues?: string[];
  };
  gate_decision: string;
  gate_reasons: string[];
  created_at: string;
}

export interface AssetItem {
  id: string;
  client_id: string;
  campaign_id: string | null;
  workflow_run_id: string | null;
  service: string;
  asset_type: string;
  channel: string;
  title: string;
  status: string;
  regen_count: number;
  external_id: string | null;
  created_at: string;
  latest_version: AssetVersion | null;
}

export interface QueueItem {
  asset: AssetItem;
  client_name: string;
  client_slug: string;
  autonomy_policy: string;
  previous_version: AssetVersion | null;
}

export interface Campaign {
  id: string;
  name: string;
  service: string;
  goal: string;
  kpis: Array<{ metric: string; target: number; baseline: number; category: string }>;
  plan: Record<string, unknown>;
  status: string;
  starts_on: string | null;
  ends_on: string | null;
}

export interface Scorecard {
  campaign_id: string;
  campaign_name: string;
  verdict: 'too_early' | 'exceeding' | 'on_track' | 'underperforming';
  summary: string;
  elapsed_pct: number;
  kpis: Array<{
    metric: string;
    category: string;
    actual: number;
    target: number;
    prorated_target: number;
    attainment_pct: number;
  }>;
  vanity_metrics: Record<string, number>;
  voice_drift_avg_edit_distance: number;
}

export interface LeadItem {
  id: string;
  full_name: string;
  title: string;
  company: string;
  company_domain: string;
  email: string | null;
  industry: string | null;
  company_size: number;
  enrichment: Record<string, unknown>;
  enrichment_confidence: number;
  score: number;
  score_breakdown: Record<string, number>;
  status: string;
  followup_step: number;
}

export interface WorkflowStep {
  id: string;
  step_name: string;
  attempt: number;
  status: string;
  latency_ms: number;
  output_summary: Record<string, unknown>;
  error: string | null;
  started_at: string;
}

export interface LLMCallItem {
  id: string;
  agent_name: string;
  prompt_version: string;
  provider: string;
  model: string;
  input_tokens: number;
  output_tokens: number;
  cost_usd: string;
  latency_ms: number;
  status: string;
  created_at: string;
}

export interface WorkflowRunItem {
  id: string;
  client_id: string;
  campaign_id: string | null;
  workflow_name: string;
  thread_id: string;
  idempotency_key: string;
  status: string;
  state_summary: Record<string, unknown>;
  interrupt_payload: Record<string, unknown> | null;
  attempts: number;
  error: string | null;
  created_at: string;
  steps: WorkflowStep[];
  llm_calls: LLMCallItem[];
}

export interface OverviewStats {
  active_clients: number;
  pending_reviews: number;
  active_workflows: number;
  generated_assets: number;
  total_spend_usd: number;
  ai_provider: string;
  embedding_provider: string;
  integrations_mode: string;
}
