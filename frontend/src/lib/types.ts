export type UserRole = "anonymous" | "buyer" | "supplier" | "moderator" | "admin";

export interface UserOut {
  id: string;
  email: string;
  full_name: string;
  is_active: boolean;
  is_verified_email?: boolean;
  is_demo?: boolean;
  created_at?: string;
}

export interface OrgOut {
  id: string;
  name: string;
  slug: string;
  org_type: "buyer" | "supplier" | "both";
  onboarding_focus?: "buyer" | "supplier" | null;
  country: string;
  state?: string | null;
  city?: string | null;
  is_demo?: boolean;
}

export interface MembershipOut {
  id: string;
  user_id: string;
  organization_id: string;
  role: "buyer" | "supplier" | "moderator" | "admin";
  is_primary?: boolean;
}

export interface QuotaOut {
  daily_ai_jobs_limit: number;
  daily_ai_jobs_used: number;
  storage_bytes_limit: number;
  storage_bytes_used: number;
  daily_rfqs_limit: number;
  daily_rfqs_used?: number;
  alert_threshold_pct: number;
}

export interface AuthSessionResponse {
  user: UserOut;
  org: OrgOut;
  membership: MembershipOut;
  access_token: string;
  refresh_token?: string | null;
  token_type: string;
}

export interface AuthMeResponse {
  user: UserOut;
  org: OrgOut;
  membership: MembershipOut;
  quota?: QuotaOut;
  company_type?: "buyer" | "supplier" | "both" | null;
  moderation_status?: "pending" | "approved" | "rejected" | "suspended" | null;
}

export interface CategoryOut {
  slug: string;
  name: string;
  description?: string;
  hs_prefixes?: string[];
  sample_hs_codes?: string[];
  allowed_units?: string[];
}

export interface CompanyPublicOut {
  id: string;
  organization_id: string;
  display_name: string;
  company_type: "buyer" | "supplier" | "both";
  country: string;
  state_province?: string | null;
  city?: string | null;
  description?: string | null;
  primary_categories: string[];
  export_markets?: string[];
  website?: string | null;
  public_contact_email?: string | null;
  public_contact_phone?: string | null;
  show_public_rfqs?: boolean;
  verification_status: "unverified" | "pending" | "verified" | "rejected" | "expired";
  moderation_status: "pending" | "approved" | "rejected" | "suspended";
  product_count?: number;
  verified_badges?: string[];
  verification_checked_at?: string | null;
  verification_claims?: { type: string; scope: string; status: string; checked_at: string; expires_at?: string | null; source_url?: string | null }[];
  is_demo: boolean;
  created_at?: string;
}

export interface CompanyPrivateOut extends CompanyPublicOut {
  legal_name: string;
  show_contact_publicly: boolean;
  iec_number?: string | null;
  gstin_number?: string | null;
  apeda_rcmc_number?: string | null;
}

export interface ProductOut {
  id: string;
  company_id: string;
  organization_id: string;
  title: string;
  slug?: string;
  category_slug: string;
  hs_code: string;
  variety_grade?: string | null;
  description?: string | null;
  origin_country: string;
  origin_state?: string | null;
  destination_markets: string[];
  moq: number | string;
  unit: string;
  price_min_usd?: number | string | null;
  price_max_usd?: number | string | null;
  available_quantity?: number | string | null;
  gst_rate_percent?: number | string | null;
  incoterm?: string | null;
  incoterms_edition?: string | null;
  named_place?: string | null;
  lead_time_days?: number | null;
  payment_terms?: string | null;
  availability_status: "in_stock" | "seasonal" | "made_to_order" | "out_of_stock";
  harvest_season?: string | null;
  packaging_details?: string | null;
  certifications?: string[];
  moderation_status: "pending" | "approved" | "rejected";
  is_demo: boolean;
  supplier_name?: string | null;
  supplier_verification_status?: string | null;
  company_name?: string | null;
  company_country?: string | null;
  company_verification_status?: string | null;
  company_type?: string | null;
  disclosure?: {
    listing_type: "marketplace_listing" | string;
    availability_basis: string;
    price_basis: string;
    government_record_status: string;
    claims_note: string;
  };
  created_at?: string;
}

export interface RFQOut {
  id: string;
  buyer_org_id: string;
  buyer_user_id?: string;
  title: string;
  category_slug: string;
  hs_code?: string | null;
  description?: string | null;
  quantity: number | string;
  unit: string;
  target_price_usd?: number | string | null;
  origin_country_preference?: string | null;
  destination_country: string;
  incoterm: string;
  delivery_timeline?: string | null;
  delivery_date?: string | null;
  status: "open" | "quoted" | "negotiating" | "awarded" | "closed" | "cancelled";
  is_public_to_suppliers?: boolean;
  buyer_country?: string | null;
  quote_count?: number;
  quality_score?: number;
  expires_at?: string | null;
  is_demo: boolean;
  created_at?: string;
}

export interface PublicRFQOut {
  id: string;
  title: string;
  category_slug: string;
  hs_code?: string | null;
  quantity: number | string;
  unit: string;
  destination_country: string;
  origin_country_preference?: string | null;
  target_price_usd?: number | string | null;
  incoterm: string;
  delivery_timeline?: string | null;
  delivery_date?: string | null;
  specifications?: string | null;
  description?: string | null;
  status?: string;
  created_at?: string;
  expires_at?: string | null;
  buyer_country?: string | null;
  buyer_verification_status?: string | null;
  quote_count?: number;
  quality_score?: number;
  is_demo?: boolean;
}

export interface QuoteOut {
  id: string;
  rfq_id: string;
  rfq_title?: string | null;
  rfq_status?: string | null;
  buyer_country?: string | null;
  destination_country?: string | null;
  supplier_org_id: string;
  supplier_company_id?: string;
  supplier_company_name?: string | null;
  supplier_country?: string | null;
  supplier_verification_status?: string | null;
  product_id?: string | null;
  product_title?: string | null;
  unit_price_usd?: number | string | null;
  unit_price?: number | string;
  currency?: string;
  revision?: number;
  specifications?: string | null;
  quantity_offered: number | string;
  unit: string;
  moq_offered: number | string;
  incoterm: string;
  lead_time_days: number;
  valid_until?: string | null;
  notes?: string | null;
  status: "submitted" | "under_review" | "accepted" | "rejected" | "withdrawn";
  is_demo?: boolean;
  created_at?: string;
}

export interface InquiryOut {
  id: string;
  subject: string;
  buyer_org_id: string;
  supplier_org_id: string;
  rfq_id?: string | null;
  order_id?: string | null;
  product_id?: string | null;
  status: "open" | "closed";
  counterparty_company_name?: string | null;
  counterparty_company_id?: string | null;
  product_title?: string | null;
  rfq_title?: string | null;
  message_count?: number;
  unread_count?: number;
  last_message_preview?: string | null;
  is_demo?: boolean;
  created_at?: string;
}

export interface MessageOut {
  id: string;
  thread_id: string;
  sender_org_id: string;
  sender_user_id: string;
  body: string;
  attachment_file_id?: string | null;
  attachment_filename?: string | null;
  created_at: string;
}

export interface HsSuggestionOut {
  keyword?: string;
  hs_code: string;
  category: string;
  description: string;
}

export interface ShipmentStatusOut {
  id: string;
  order_id: string;
  record_type: string;
  doc_or_milestone_name: string;
  status: string;
  reference_note?: string | null;
  file_id?: string | null;
  attachment_filename?: string | null;
  created_at?: string;
}

export interface OrderOut {
  id: string;
  order_number: string;
  rfq_id?: string | null;
  rfq_title?: string | null;
  hs_code?: string | null;
  destination_country?: string | null;
  quote_id?: string | null;
  buyer_org_id: string;
  supplier_org_id: string;
  buyer_company_name?: string | null;
  supplier_company_name?: string | null;
  product_title: string;
  category_slug: string;
  quantity: number | string;
  unit: string;
  agreed_unit_price_usd?: number | string | null;
  agreed_total_usd?: number | string | null;
  agreed_unit_price?: number | string;
  agreed_total?: number | string;
  currency?: string;
  status_history?: { status: string; at: string }[];
  incoterm: string;
  payment_terms_note: string;
  status: string;
  is_live_payment_enabled?: boolean;
  disclaimer?: string;
  is_demo?: boolean;
  shipment_statuses?: ShipmentStatusOut[];
  created_at?: string;
}

export interface TradeExecutionIntegrationOut {
  key: string;
  name: string;
  status: "not_connected" | string;
  enabled: boolean;
  legal_review_required: boolean;
  provider_review_required: boolean;
  description: string;
}

export interface VerificationEvidenceOut {
  id: string;
  verification_record_id: string;
  organization_id: string;
  file_id: string;
  evidence_label: string;
  submitted_by_user_id: string;
  created_at?: string;
}

export interface VerificationRecordOut {
  id: string;
  company_id: string;
  organization_id: string;
  verification_type: string;
  identifier_value: string;
  source_name: string;
  source_url?: string | null;
  verification_scope: string;
  status: "pending" | "verified" | "rejected" | "expired" | "needs_clarification" | "unverified" | "unavailable";
  reviewed_at?: string | null;
  review_notes?: string | null;
  verified_at?: string | null;
  checked_at?: string | null;
  external_status?: "verified" | "unverified" | "unavailable" | string | null;
  expires_at?: string | null;
  is_demo?: boolean;
  created_at?: string;
}

export interface ConnectorStatusOut {
  verification_type: string;
  label: string;
  configured: boolean;
  status: "available" | "unavailable" | string;
  official_portal_url: string;
  reason?: string | null;
  checked_at: string;
}

export interface VerificationCheckOut {
  verification: VerificationRecordOut;
  connector_status: "verified" | "unverified" | "unavailable" | string;
  connector_configured: boolean;
  official_portal_url: string;
  checked_at: string;
  message: string;
  evidence_file_id?: string | null;
  raw_summary?: Record<string, unknown> | null;
}

export interface TradeSourceOut {
  source_id: string;
  source_name: string;
  source_url: string;
  data_category: string;
  provides_contact_data: boolean;
  supports_live_api: boolean;
  live_configured: boolean;
  active_mode: string;
  license_name: string;
  terms_summary: string;
  rate_limit?: {
    requests_per_minute: number;
    requests_per_day: number;
    burst_limit: number;
    notes: string;
  };
}

export interface TradeObservationOut {
  id: string;
  commodity_name?: string;
  hs_code: string;
  category?: string;
  reporter_country: string;
  partner_country: string;
  trade_flow?: string;
  period_year: number;
  quantity?: number | null;
  quantity_unit?: string | null;
  value_usd?: number | null;
  provenance?: {
    source_name: string;
    license_name: string;
    source_url: string;
    data_category: string;
    is_demo?: boolean;
  };
}

export interface MatchResultOut {
  candidate_id?: string;
  company_id?: string;
  org_id?: string;
  company_name?: string;
  product_name?: string;
  product_title?: string;
  category?: string;
  hs_code?: string;
  origin_country?: string;
  moq?: number;
  unit?: string;
  verification_tier?: string;
  score?: number;
  qualified?: boolean;
  breakdown?: {
    total_score: number;
    hs_score: number;
    product_score: number;
    geo_score: number;
    moq_score: number;
    verification_score: number;
  };
  reasons?: string[];
  is_demo?: boolean;
}

export interface ResearchJobOut {
  job_id?: string;
  id?: string;
  job_type: string;
  title?: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  ai_provider_used?: string | null;
  ai_summary?: string | null;
  error_message?: string | null;
  created_at?: string;
}

export interface OutreachDraftOut {
  draft_id?: string;
  id?: string;
  recipient_company?: string;
  recipient_contact?: string;
  channel: "email" | "marketplace_message" | "in_app";
  product_name?: string;
  hs_code?: string;
  subject: string;
  body: string;
  status?: string;
  ai_provider_used?: string;
  created_at?: string;
}

export interface AIStatusOut {
  configured_mode: string;
  active_provider: string;
  ollama_available: boolean;
  ollama_model?: string | null;
  openai_compatible_configured: boolean;
  deterministic_fallback_ready: boolean;
  requires_api_key_for_core_flows: boolean;
}

export interface SavedLeadOut {
  target_is_demo?: boolean;
  id: string;
  organization_id: string;
  user_id: string;
  target_type: string;
  target_id: string;
  notes?: string | null;
  tags: string[];
  status?: "shortlisted" | "contacted" | "evaluating" | "archived";
  target_title?: string | null;
  target_subtitle?: string | null;
  target_country?: string | null;
  target_verification_status?: string | null;
  target_category?: string | null;
  target_url?: string | null;
  company_type?: "buyer" | "supplier" | "both" | null;
  created_at?: string;
}

export interface NotificationOut {
  id: string;
  user_id: string;
  organization_id: string;
  kind: string;
  title: string;
  body: string;
  translation_language?: string | null;
  original_title?: string | null;
  original_body?: string | null;
  link_url?: string | null;
  is_read: boolean;
  created_at: string;
}

export interface PrivacyRequestOut {
  id: string;
  request_type: "export" | "deletion" | "correction";
  status: string;
  reason?: string | null;
  retention_notice?: string | null;
  export_payload_json?: Record<string, unknown> | null;
  completed_at?: string | null;
  created_at: string;
}

export interface AuditLogOut {
  id: string;
  request_id?: string | null;
  actor_user_id?: string | null;
  actor_org_id?: string | null;
  action: string;
  resource_type: string;
  resource_id?: string | null;
  metadata_json?: Record<string, unknown>;
  created_at: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
