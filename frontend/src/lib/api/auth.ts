import type {
  AccountProgress,
  AuthResult,
  DietMateUser,
  LoginPayload,
  RegisterPayload
} from "@/types/auth";
import {
  getLocalAccountProgress,
  getAccessToken,
  saveAccessToken,
  saveCurrentUser,
  clearDietMateSession
} from "@/lib/storage/session";
import { hydrateAccountData } from "@/lib/api/profile";

const API_BASE_URL = process.env.NEXT_PUBLIC_API_BASE_URL?.replace(/\/+$/, "");
function buildAuthHeaders(): Record<string, string> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  const token = getAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

async function postAuth<T>(path: string, payload?: unknown): Promise<T> {
  if (!API_BASE_URL) {
    throw new Error("NEXT_PUBLIC_API_BASE_URL belum diatur.");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: "POST",
      headers: buildAuthHeaders(),
      credentials: "include",
      body: payload ? JSON.stringify(payload) : undefined,
      cache: "no-store"
    });
  } catch {
    throw new Error("Tidak dapat terhubung ke server DietMate. Periksa koneksi backend.");
  }

  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const message = typeof body?.detail === "string"
      ? body.detail
      : typeof body?.message === "string"
        ? body.message
        : `Permintaan gagal (HTTP ${response.status}).`;
    throw new Error(message);
  }
  return body as T;
}

function normalizeAuthResult(
  result: AuthResult | { user: DietMateUser; onboarding_status?: AccountProgress; access_token?: string }
): AuthResult {
  const progress = "progress" in result
    ? result.progress
    : result.onboarding_status ?? getLocalAccountProgress();
  return { user: result.user, progress, access_token: result.access_token };
}

export async function registerAccount(payload: RegisterPayload): Promise<DietMateUser> {
  const result = await postAuth<{ user: DietMateUser; access_token?: string }>(
    "/api/v1/auth/register",
    payload
  );
  clearDietMateSession();
  if (result.access_token) saveAccessToken(result.access_token);
  saveCurrentUser(result.user);
  return result.user;
}

export async function loginAccount(payload: LoginPayload): Promise<AuthResult> {
  const response = await postAuth<AuthResult | { user: DietMateUser; onboarding_status?: AccountProgress }>(
    "/api/v1/auth/login",
    payload
  );
  const result = normalizeAuthResult(response);
  // Hapus data akun sebelumnya di tab ini agar tidak terbawa ke akun yang baru login.
  clearDietMateSession();
  if (result.access_token) saveAccessToken(result.access_token);
  saveCurrentUser(result.user);
  try {
    await hydrateAccountData();
  } catch (err) {
    // Login tetap berhasil; data akun akan diisi ulang saat user melengkapi form.
    console.warn("Gagal memuat data akun dari server:", err);
  }
  return result;
}

export async function logoutAccount(): Promise<void> {
  try {
    await postAuth<{ message?: string }>("/api/v1/auth/logout");
  } finally {
    // Token stateless: sesi lokal selalu dihapus walaupun request logout gagal.
    // Data akun ada di server, jadi seluruh cache sesi ikut dihapus.
    clearDietMateSession();
  }
}

export function getRouteAfterLogin(progress: AccountProgress): string {
  if (progress.has_meal_plan) return "/dashboard";
  if (progress.profile_completed) return "/preferensi";
  return "/profil";
}
