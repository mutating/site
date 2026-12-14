export interface User {
  id: string;
  email: string;
  first_name: string;
  last_name: string;
  nickname: string | null;
  avatar_version: string | null;
}
export interface CompanyAppearance {
  avatar_version: string | null;
  background_version: string | null;
}
export interface Company extends Partial<CompanyAppearance> {
  id: string;
  name: string;
  name_key?: string;
  created_by_user_id: string;
  my_role: Role;
  my_permissions: Permission[];
  my_membership_id: string;
  computer_count: number;
  member_count: number;
}
export type Role = "creator" | "admin" | "user";
export type Permission =
  | "members.read"
  | "members.manage"
  | "resources.read"
  | "resources.manage"
  | "execution.read"
  | "execution.run"
  | "tokens.read"
  | "tokens.manage"
  | "company.manage";
export type MemberProfile = Omit<User, "email">;
export interface Membership {
  id: string;
  user_id: string;
  company_id: string;
  role: Role;
  permissions: Permission[] | null;
  effective_permissions: Permission[];
  user: MemberProfile;
}
export interface Invitation {
  id: string;
  company_id: string;
  company_name: string;
  name_key?: string;
  role: Role;
  permissions: Permission[] | null;
  effective_permissions: Permission[];
  email: string | null;
  status: "pending" | "accepted" | "declined" | "revoked" | "expired";
  expires_at: string;
  computer_count: number;
  member_count: number;
  link_version?: string | null;
  link_check_revision?: number | null;
}
export interface CreatedInvitation extends Invitation {
  token: string;
}
export type InvitationLinkCheck = Pick<Invitation, "id" | "status" | "link_version" | "link_check_revision">;
export type OrganizationMembershipCheck = { id: string; revision: number };

export type TokenScope = "read" | "execute" | "manage";
export interface ApiToken {
  id: string;
  created_at: string;
  ownership_id: string;
  created_by_user_id: string;
  user_id: string | null;
  company_id: string | null;
  issuer: MemberProfile;
  name: string;
  purpose: "api";
  scopes: TokenScope[];
  expires_at: string | null;
  revoked_at: string | null;
}
export interface IssuedApiToken extends ApiToken {
  token: string;
}
export interface Resource {
  code: string;
  total: number;
  free: number;
  occupied: number;
}
export interface Summary {
  as_of: string;
  only_available: boolean;
  resources: Resource[];
  computer_count: number;
}
export interface CapacityPoint {
  at: string;
  cpu_millis: number;
  memory_bytes: number;
  cpu_occupied_millis: number;
  memory_occupied_bytes: number;
}
export interface CapacityHistory {
  from_time: string;
  to_time: string;
  as_of: string;
  available_from: string;
  points: CapacityPoint[];
}
export interface PoolHistoryPoint {
  at: string;
  cpu_millis: number;
  cpu_occupied_millis: number;
  memory_bytes: number;
  memory_occupied_bytes: number;
}
export interface PoolHistory {
  from_time: string;
  to_time: string;
  points: PoolHistoryPoint[];
  sampled: boolean;
}
export type ComputerSort = "id" | "online";
export interface ComputerHost {
  host_os?: string | null;
  host_architecture?: string | null;
}
export interface Computer extends ComputerHost {
  id: string;
  name: string | null;
  os: string;
  architecture: string;
  runtime: string;
  cpu_millis: number;
  memory_bytes: number;
  reserved_cpu: number;
  reserved_memory: number;
  free_cpu: number;
  free_memory: number;
  accepting_work: boolean;
  enabled: boolean;
  online: boolean;
  session_active?: boolean;
  session_id: string | null;
  lease_expires_at: string | null;
  pi_equivalent?: number | null;
}
export interface ConnectedPool {
  company_id: string | null;
  name: string | null;
}
export interface ConnectedComputer extends ComputerHost {
  id: string;
  name: string | null;
  os: string;
  architecture: string;
  runtime: string;
  online: boolean;
  pool: ConnectedPool | null;
  pool_membership_id: string | null;
  pool_revision: number;
  connection_revision: number;
  can_move: boolean;
  pi_equivalent?: number | null;
}
export interface ConnectedComputerPage {
  items: ConnectedComputer[];
  total: number;
  online: number;
}
export interface BenchmarkResult {
  id: string;
  run_id: string;
  created_at: string;
  computer_id: string;
  benchmark_name: string;
  benchmarker_version: string;
  number: number;
}
export interface Pool {
  id: string;
  kind: "users" | "companies";
  name: string;
}
