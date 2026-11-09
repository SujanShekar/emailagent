import React, { useEffect, useState, useRef } from "react";
import { apiFetch } from "./api";
import {
  ShieldCheck,
  Mail,
  KeyRound,
  CheckCircle2,
  AlertCircle,
  ExternalLink,
  RefreshCw,
  LogOut,
  ChevronDown,
  ChevronUp,
  Server,
  Database,
  Clock,
  Layers,
  Sparkles,
  Receipt,
} from "lucide-react";

interface AuthStatus {
  authenticated: boolean;
  status: "idle" | "in_progress" | "connected" | "error";
  email: string | null;
  error_message: string | null;
  auth_url: string | null;
}

interface CredentialsInfo {
  configured: boolean;
  source?: string;
  client_id_preview?: string;
}

interface SyncStatus {
  authenticated: boolean;
  activity: "idle" | "backfilling" | "polling" | "error";
  progress_message: string;
  backfill_status: "not_started" | "running" | "completed" | "failed";
  history_id: string | null;
  last_synced_at: string | null;
  candidate_count: number;
  processed_count: number;
  last_error: string | null;
  next_poll_at: string | null;
}

interface ParseStats {
  pending_count: number;
  completed_count: number;
  total_candidates: number;
  transactions_count: number;
}

interface CandidateMessage {
  message_id: string;
  thread_id: string | null;
  status: string;
  created_at: string | null;
}

interface TransactionItem {
  id: string;
  merchant_name: string;
  amount: number;
  currency: string;
  direction: string;
  category: string;
  date: string;
  payment_method: string | null;
  reference_id: string | null;
  confidence: number;
  verified: boolean;
}

export default function App() {
  const [authStatus, setAuthStatus] = useState<AuthStatus>({
    authenticated: false,
    status: "idle",
    email: null,
    error_message: null,
    auth_url: null,
  });

  const [credentials, setCredentials] = useState<CredentialsInfo>({ configured: false });
  const [showCredForm, setShowCredForm] = useState(false);
  const [clientIdInput, setClientIdInput] = useState("");
  const [clientSecretInput, setClientSecretInput] = useState("");
  const [credSaving, setCredSaving] = useState(false);
  const [credMsg, setCredMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);

  const [syncStatus, setSyncStatus] = useState<SyncStatus>({
    authenticated: false,
    activity: "idle",
    progress_message: "Ready",
    backfill_status: "not_started",
    history_id: null,
    last_synced_at: null,
    candidate_count: 0,
    processed_count: 0,
    last_error: null,
    next_poll_at: null,
  });

  const [parseStats, setParseStats] = useState<ParseStats>({
    pending_count: 0,
    completed_count: 0,
    total_candidates: 0,
    transactions_count: 0,
  });

  const [candidates, setCandidates] = useState<CandidateMessage[]>([]);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [isStartingAuth, setIsStartingAuth] = useState(false);
  const [isDisconnecting, setIsDisconnecting] = useState(false);
  const [isTriggeringSync, setIsTriggeringSync] = useState(false);
  const [isProcessingQueue, setIsProcessingQueue] = useState(false);

  const authPollRef = useRef<number | null>(null);
  const syncPollRef = useRef<number | null>(null);

  const fetchAuthStatus = async () => {
    try {
      const res = await apiFetch("/api/auth/google/status");
      if (res.ok) {
        const data: AuthStatus = await res.json();
        setAuthStatus(data);
      }
    } catch (err) {
      console.error("Failed to fetch auth status", err);
    }
  };

  const fetchCredentials = async () => {
    try {
      const res = await apiFetch("/api/auth/credentials");
      if (res.ok) {
        const data: CredentialsInfo = await res.json();
        setCredentials(data);
      }
    } catch (err) {
      console.error("Failed to fetch credentials info", err);
    }
  };

  const fetchSyncStatus = async () => {
    try {
      const res = await apiFetch("/api/sync/status");
      if (res.ok) {
        const data: SyncStatus = await res.json();
        setSyncStatus(data);
      }
    } catch (err) {
      console.error("Failed to fetch sync status", err);
    }
  };

  const fetchParseStats = async () => {
    try {
      const res = await apiFetch("/api/parse/stats");
      if (res.ok) {
        const data: ParseStats = await res.json();
        setParseStats(data);
      }
    } catch (err) {
      console.error("Failed to fetch parse stats", err);
    }
  };

  const fetchCandidates = async () => {
    try {
      const res = await apiFetch("/api/sync/candidates?limit=25");
      if (res.ok) {
        const data = await res.json();
        setCandidates(data.items || []);
      }
    } catch (err) {
      console.error("Failed to fetch candidate emails", err);
    }
  };

  const fetchTransactions = async () => {
    try {
      const res = await apiFetch("/api/parse/transactions?limit=25");
      if (res.ok) {
        const data = await res.json();
        setTransactions(data.items || []);
      }
    } catch (err) {
      console.error("Failed to fetch transactions", err);
    }
  };

  useEffect(() => {
    fetchAuthStatus();
    fetchCredentials();
    fetchSyncStatus();
    fetchParseStats();
    fetchCandidates();
    fetchTransactions();
  }, []);

  // Poll auth status when auth is in progress
  useEffect(() => {
    if (authStatus.status === "in_progress") {
      authPollRef.current = window.setInterval(async () => {
        await fetchAuthStatus();
        await fetchSyncStatus();
      }, 1500);
    } else {
      if (authPollRef.current) {
        clearInterval(authPollRef.current);
        authPollRef.current = null;
      }
    }
    return () => {
      if (authPollRef.current) clearInterval(authPollRef.current);
    };
  }, [authStatus.status]);

  // Poll sync status, parse stats, candidates and transactions when authenticated
  useEffect(() => {
    if (authStatus.authenticated) {
      syncPollRef.current = window.setInterval(async () => {
        await fetchSyncStatus();
        await fetchParseStats();
        await fetchCandidates();
        await fetchTransactions();
      }, 2500);
    } else {
      if (syncPollRef.current) {
        clearInterval(syncPollRef.current);
        syncPollRef.current = null;
      }
    }
    return () => {
      if (syncPollRef.current) clearInterval(syncPollRef.current);
    };
  }, [authStatus.authenticated]);

  const handleStartAuth = async () => {
    setIsStartingAuth(true);
    setCredMsg(null);
    try {
      const res = await apiFetch("/api/auth/google/start", { method: "POST" });
      const data = await res.json();

      if (!res.ok) throw new Error(data.detail || "Failed to start Google OAuth flow");

      setAuthStatus((prev) => ({
        ...prev,
        status: "in_progress",
        auth_url: data.auth_url,
        error_message: null,
      }));
    } catch (err: any) {
      setAuthStatus((prev) => ({
        ...prev,
        status: "error",
        error_message: err.message,
      }));
    } finally {
      setIsStartingAuth(false);
    }
  };

  const handleDisconnect = async () => {
    if (!window.confirm("Are you sure you want to disconnect Gmail? This will revoke the token and remove secrets from your OS keychain.")) {
      return;
    }
    setIsDisconnecting(true);
    try {
      const res = await apiFetch("/api/auth/google/disconnect", { method: "POST" });
      if (res.ok) {
        await fetchAuthStatus();
        await fetchSyncStatus();
        setCandidates([]);
        setTransactions([]);
      }
    } catch (err) {
      console.error("Failed to disconnect", err);
    } finally {
      setIsDisconnecting(false);
    }
  };

  const handleTriggerSync = async () => {
    setIsTriggeringSync(true);
    try {
      await apiFetch("/api/sync/trigger", { method: "POST" });
      await fetchSyncStatus();
    } catch (err) {
      console.error("Failed to trigger sync", err);
    } finally {
      setIsTriggeringSync(false);
    }
  };

  const handleTriggerBackfill = async () => {
    setIsTriggeringSync(true);
    try {
      await apiFetch("/api/sync/backfill", { method: "POST" });
      await fetchSyncStatus();
    } catch (err) {
      console.error("Failed to trigger backfill", err);
    } finally {
      setIsTriggeringSync(false);
    }
  };

  const handleProcessQueue = async () => {
    setIsProcessingQueue(true);
    try {
      await apiFetch("/api/parse/process?batch_size=50", { method: "POST" });
      await fetchParseStats();
      await fetchCandidates();
      await fetchTransactions();
    } catch (err) {
      console.error("Failed to trigger parsing", err);
    } finally {
      setIsProcessingQueue(false);
    }
  };

  const handleSaveCredentials = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!clientIdInput.trim() || !clientSecretInput.trim()) {
      setCredMsg({ type: "error", text: "Please enter both Client ID and Client Secret." });
      return;
    }

    setCredSaving(true);
    setCredMsg(null);
    try {
      const res = await apiFetch("/api/auth/credentials", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          client_id: clientIdInput.trim(),
          client_secret: clientSecretInput.trim(),
        }),
      });

      if (!res.ok) {
        const data = await res.json();
        throw new Error(data.detail || "Failed to save credentials");
      }

      setCredMsg({ type: "success", text: "Credentials saved securely to OS Keychain!" });
      setShowCredForm(false);
      setClientIdInput("");
      setClientSecretInput("");
      await fetchCredentials();
    } catch (err: any) {
      setCredMsg({ type: "error", text: err.message });
    } finally {
      setCredSaving(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0b0f19] text-gray-100 flex flex-col font-sans selection:bg-purple-500/30">
      {/* Top Navigation */}
      <header className="border-b border-gray-800/80 bg-[#0d121f]/90 backdrop-blur sticky top-0 z-50">
        <div className="max-w-6xl mx-auto px-6 h-16 flex items-center justify-between">
          <div className="flex items-center space-x-3">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-tr from-purple-600 to-indigo-500 flex items-center justify-center shadow-lg shadow-purple-500/20">
              <Mail className="w-5 h-5 text-white" />
            </div>
            <div>
              <span className="font-bold text-lg tracking-tight bg-gradient-to-r from-white via-gray-200 to-gray-400 bg-clip-text text-transparent">
                Payment Dashboard
              </span>
              <span className="ml-2 text-xs font-semibold px-2 py-0.5 rounded-full bg-purple-500/10 text-purple-400 border border-purple-500/20">
                Phase 3 Parser
              </span>
            </div>
          </div>

          <div className="flex items-center space-x-3 text-xs">
            <div className="hidden sm:flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-gray-900 border border-gray-800 text-gray-400">
              <Database className="w-3.5 h-3.5 text-indigo-400" />
              <span>SQLCipher Encrypted</span>
            </div>
            <div className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-gray-900 border border-gray-800 text-gray-400">
              <Server className="w-3.5 h-3.5 text-emerald-400" />
              <span>127.0.0.1:8000</span>
            </div>
            <div className="flex items-center space-x-1.5 px-3 py-1.5 rounded-lg bg-gray-900 border border-gray-800 text-gray-400">
              <ShieldCheck className="w-3.5 h-3.5 text-purple-400" />
              <span>OS Keychain</span>
            </div>
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-5xl w-full mx-auto px-6 py-10 flex flex-col justify-start space-y-8">
        {/* Connected Dashboard View */}
        {authStatus.authenticated ? (
          <div className="space-y-6">
            {/* Header Status Bar */}
            <div className="bg-[#111827] border border-gray-800 rounded-2xl p-6 shadow-xl flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div className="flex items-center space-x-4">
                <div className="w-12 h-12 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center">
                  <CheckCircle2 className="w-6 h-6 text-emerald-400" />
                </div>
                <div>
                  <div className="flex items-center space-x-2">
                    <h2 className="text-xl font-bold text-white">Gmail Connected</h2>
                    <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-semibold bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                      Live
                    </span>
                  </div>
                  <p className="text-xs sm:text-sm text-gray-400 mt-0.5">
                    {authStatus.email ? (
                      <span>Authenticated as <strong className="text-gray-200">{authStatus.email}</strong></span>
                    ) : (
                      "OAuth 2.0 PKCE Session Active"
                    )}
                  </p>
                </div>
              </div>

              <div className="flex items-center space-x-3">
                <button
                  onClick={handleProcessQueue}
                  disabled={isProcessingQueue || parseStats.pending_count === 0}
                  className="px-4 py-2 rounded-xl bg-gradient-to-r from-emerald-600 to-teal-600 hover:from-emerald-500 hover:to-teal-500 text-white text-xs font-semibold shadow-md shadow-emerald-600/20 transition flex items-center space-x-2 disabled:opacity-50 cursor-pointer"
                  title="Run layered parsers on queued PENDING emails"
                >
                  <Sparkles className={`w-3.5 h-3.5 ${isProcessingQueue ? "animate-spin" : ""}`} />
                  <span>{isProcessingQueue ? "Parsing..." : "Parse Queued Emails"}</span>
                </button>

                <button
                  onClick={handleTriggerSync}
                  disabled={isTriggeringSync || syncStatus.activity !== "idle"}
                  className="px-3.5 py-2 rounded-xl bg-purple-600 hover:bg-purple-500 text-white text-xs font-semibold shadow-md shadow-purple-600/20 transition flex items-center space-x-2 disabled:opacity-50 cursor-pointer"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${syncStatus.activity !== "idle" ? "animate-spin" : ""}`} />
                  <span>{syncStatus.activity === "idle" ? "Sync Now" : "Syncing..."}</span>
                </button>

                <button
                  onClick={handleTriggerBackfill}
                  disabled={isTriggeringSync || syncStatus.activity !== "idle"}
                  className="px-3 py-2 rounded-xl bg-gray-800 hover:bg-gray-700 text-gray-200 text-xs font-medium border border-gray-700/60 transition disabled:opacity-50"
                  title="Re-run candidate pre-filter backfill"
                >
                  <span>Full Backfill</span>
                </button>

                <button
                  onClick={handleDisconnect}
                  disabled={isDisconnecting}
                  className="px-3 py-2 rounded-xl bg-gray-800/80 hover:bg-red-950/40 hover:text-red-400 text-gray-400 border border-gray-700/60 hover:border-red-500/30 text-xs font-medium transition flex items-center space-x-1.5"
                >
                  {isDisconnecting ? <RefreshCw className="w-3.5 h-3.5 animate-spin" /> : <LogOut className="w-3.5 h-3.5" />}
                  <span>Disconnect</span>
                </button>
              </div>
            </div>

            {/* Sync & Parser Metrics Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="bg-[#111827] border border-gray-800 rounded-2xl p-4 shadow-xl">
                <span className="text-gray-500 uppercase tracking-wider text-[10px] font-semibold block mb-1">
                  Queued Candidates
                </span>
                <div className="text-2xl font-black text-white font-mono">{parseStats.total_candidates}</div>
                <div className="flex items-center space-x-2 mt-1 text-[11px]">
                  <span className="text-amber-400 font-semibold">{parseStats.pending_count} PENDING</span>
                  <span className="text-gray-600">&bull;</span>
                  <span className="text-emerald-400 font-semibold">{parseStats.completed_count} COMPLETED</span>
                </div>
              </div>

              <div className="bg-[#111827] border border-gray-800 rounded-2xl p-4 shadow-xl">
                <span className="text-gray-500 uppercase tracking-wider text-[10px] font-semibold block mb-1">
                  Extracted Transactions
                </span>
                <div className="text-2xl font-black text-emerald-400 font-mono">{parseStats.transactions_count}</div>
                <span className="text-[11px] text-gray-400 mt-0.5 block">Deduplicated in SQLCipher</span>
              </div>

              <div className="bg-[#111827] border border-gray-800 rounded-2xl p-4 shadow-xl">
                <span className="text-gray-500 uppercase tracking-wider text-[10px] font-semibold block mb-1">
                  Sync Engine Status
                </span>
                <div className="text-sm font-bold text-purple-300 mt-1 flex items-center space-x-1.5">
                  <Clock className="w-4 h-4 text-purple-400" />
                  <span className="capitalize">{syncStatus.activity}</span>
                </div>
                <span className="text-[11px] text-gray-400 mt-0.5 block">APScheduler (10-min interval)</span>
              </div>

              <div className="bg-[#111827] border border-gray-800 rounded-2xl p-4 shadow-xl">
                <span className="text-gray-500 uppercase tracking-wider text-[10px] font-semibold block mb-1">
                  Active Parsers
                </span>
                <div className="text-sm font-semibold text-gray-200 mt-1 flex items-center space-x-1">
                  <Sparkles className="w-3.5 h-3.5 text-amber-400" />
                  <span>Swiggy, Uber, Spotify</span>
                </div>
                <span className="text-[11px] text-gray-400 mt-0.5 block">+ Stage C Generic Extractor</span>
              </div>
            </div>

            {/* Extracted Transactions Table */}
            <div className="bg-[#111827] border border-gray-800 rounded-2xl p-6 shadow-xl">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2">
                  <Receipt className="w-4 h-4 text-emerald-400" />
                  <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                    Extracted Financial Transactions ({transactions.length})
                  </h3>
                </div>
                <span className="text-xs text-gray-400">
                  Deduplicated on Reference ID & Date/Amount
                </span>
              </div>

              {transactions.length === 0 ? (
                <div className="text-center py-8 border border-dashed border-gray-800 rounded-xl text-gray-500 text-xs">
                  <Receipt className="w-8 h-8 text-gray-600 mx-auto mb-2" />
                  <p className="font-semibold text-gray-400">No transactions extracted yet.</p>
                  <p className="mt-1 text-gray-500">
                    Click <strong className="text-emerald-400">"Parse Queued Emails"</strong> above to extract bills and receipts from candidate emails.
                  </p>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs text-gray-300">
                    <thead className="bg-[#0b0f19] text-gray-400 uppercase text-[10px] tracking-wider border-b border-gray-800">
                      <tr>
                        <th className="px-4 py-2.5 font-semibold">Merchant</th>
                        <th className="px-4 py-2.5 font-semibold">Amount</th>
                        <th className="px-4 py-2.5 font-semibold">Date</th>
                        <th className="px-4 py-2.5 font-semibold">Category</th>
                        <th className="px-4 py-2.5 font-semibold">Reference ID</th>
                        <th className="px-4 py-2.5 font-semibold">Confidence</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-800/60 font-mono text-[11px]">
                      {transactions.map((t) => (
                        <tr key={t.id} className="hover:bg-gray-800/30 transition">
                          <td className="px-4 py-2.5 font-bold text-white font-sans">{t.merchant_name}</td>
                          <td className="px-4 py-2.5 text-emerald-400 font-bold">
                            {t.currency} {t.amount.toLocaleString(undefined, { minimumFractionDigits: 2 })}
                          </td>
                          <td className="px-4 py-2.5 text-gray-400">{t.date}</td>
                          <td className="px-4 py-2.5 font-sans">
                            <span className="px-2 py-0.5 rounded-full text-[10px] bg-purple-500/10 text-purple-400 border border-purple-500/20">
                              {t.category}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-gray-400 truncate max-w-[150px]">{t.reference_id || "—"}</td>
                          <td className="px-4 py-2.5 font-sans">
                            <span className={`px-2 py-0.5 rounded-full text-[10px] font-semibold ${t.confidence >= 0.9 ? "bg-emerald-500/10 text-emerald-400 border border-emerald-500/20" : "bg-amber-500/10 text-amber-400 border border-amber-500/20"}`}>
                              {Math.round(t.confidence * 100)}%
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            {/* Candidate Queue Feed */}
            <div className="bg-[#111827] border border-gray-800 rounded-2xl p-6 shadow-xl">
              <div className="flex items-center justify-between mb-4">
                <div className="flex items-center space-x-2">
                  <Layers className="w-4 h-4 text-purple-400" />
                  <h3 className="text-sm font-bold text-white uppercase tracking-wider">
                    Candidate Email Queue ({candidates.length} shown)
                  </h3>
                </div>
                <div className="flex items-center space-x-2 text-xs">
                  <span className="text-gray-400">Queue State:</span>
                  <span className="px-2 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20 font-mono text-[10px] font-bold">
                    {parseStats.pending_count} PENDING
                  </span>
                  <span className="px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-400 border border-emerald-500/20 font-mono text-[10px] font-bold">
                    {parseStats.completed_count} COMPLETED
                  </span>
                </div>
              </div>

              {candidates.length === 0 ? (
                <div className="text-center py-8 border border-dashed border-gray-800 rounded-xl text-gray-500 text-xs">
                  <p>No candidate emails found in the database.</p>
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs text-gray-300">
                    <thead className="bg-[#0b0f19] text-gray-400 uppercase text-[10px] tracking-wider border-b border-gray-800">
                      <tr>
                        <th className="px-4 py-2.5 font-semibold">Message ID</th>
                        <th className="px-4 py-2.5 font-semibold">Thread ID</th>
                        <th className="px-4 py-2.5 font-semibold">Status</th>
                        <th className="px-4 py-2.5 font-semibold">Discovered At</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-800/60 font-mono text-[11px]">
                      {candidates.map((msg) => (
                        <tr key={msg.message_id} className="hover:bg-gray-800/30 transition">
                          <td className="px-4 py-2.5 text-purple-300">{msg.message_id}</td>
                          <td className="px-4 py-2.5 text-gray-400">{msg.thread_id || "—"}</td>
                          <td className="px-4 py-2.5">
                            <span
                              className={`px-2 py-0.5 rounded-full text-[10px] uppercase font-sans font-bold ${
                                msg.status.toUpperCase() === "COMPLETED"
                                  ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/30"
                                  : "bg-amber-500/15 text-amber-400 border border-amber-500/30"
                              }`}
                            >
                              {msg.status.toUpperCase()}
                            </span>
                          </td>
                          <td className="px-4 py-2.5 text-gray-400 font-sans">
                            {msg.created_at ? new Date(msg.created_at).toLocaleString() : "Just now"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        ) : (
          /* Disconnected State */
          <div className="bg-[#111827] border border-gray-800 rounded-2xl p-8 shadow-2xl shadow-black/50 relative overflow-hidden">
            <div className="space-y-6">
              <div className="flex items-start space-x-4">
                <div className="w-12 h-12 rounded-2xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center flex-shrink-0">
                  <KeyRound className="w-6 h-6 text-purple-400" />
                </div>
                <div>
                  <h2 className="text-xl font-bold text-white">Connect your Gmail Account</h2>
                  <p className="text-sm text-gray-400 mt-1 leading-relaxed">
                    Authenticate securely using Google's installed app flow with PKCE on loopback (127.0.0.1). We request strictly{" "}
                    <code className="text-xs bg-gray-900 px-1.5 py-0.5 rounded text-purple-300 border border-gray-800">
                      gmail.readonly
                    </code>{" "}
                    to scan payment emails. Refresh tokens are secured in the OS Keychain and all extracted data is written to an encrypted SQLCipher database.
                  </p>
                </div>
              </div>

              {/* Status or Error Banner */}
              {authStatus.error_message && (
                <div className="bg-red-950/30 border border-red-500/30 rounded-xl p-4 flex items-start space-x-3 text-sm text-red-300">
                  <AlertCircle className="w-5 h-5 text-red-400 flex-shrink-0 mt-0.5" />
                  <div className="flex-1">
                    <strong className="block font-semibold">Authentication Error</strong>
                    <span className="text-xs text-red-300/90">{authStatus.error_message}</span>
                  </div>
                </div>
              )}

              {/* In Progress state */}
              {authStatus.status === "in_progress" ? (
                <div className="bg-purple-950/20 border border-purple-500/30 rounded-xl p-6 text-center space-y-4">
                  <div className="inline-flex items-center justify-center w-12 h-12 rounded-full bg-purple-500/10 text-purple-400 mb-2">
                    <RefreshCw className="w-6 h-6 animate-spin text-purple-400" />
                  </div>
                  <div>
                    <h3 className="text-base font-semibold text-white">Awaiting Google Authorization</h3>
                    <p className="text-sm text-gray-400 mt-1 max-w-md mx-auto">
                      A browser tab was launched. Log in to your Google Account and grant the read-only Gmail permission.
                      Google will redirect to the local loopback server on <code className="text-xs bg-gray-900 px-1.5 py-0.5 rounded text-purple-300">127.0.0.1</code> to complete the handshake.
                    </p>
                  </div>

                  {authStatus.auth_url && (
                    <div className="pt-2">
                      <a
                        href={authStatus.auth_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center space-x-2 text-xs text-purple-400 hover:text-purple-300 underline font-medium"
                      >
                        <span>If browser didn't open automatically, click here to open consent screen</span>
                        <ExternalLink className="w-3.5 h-3.5" />
                      </a>
                    </div>
                  )}
                </div>
              ) : (
                /* Primary Connect Button */
                <div className="pt-2 flex flex-col sm:flex-row items-center gap-4">
                  <button
                    onClick={handleStartAuth}
                    disabled={isStartingAuth}
                    className="w-full sm:w-auto px-7 py-3.5 rounded-xl bg-gradient-to-r from-purple-600 to-indigo-600 hover:from-purple-500 hover:to-indigo-500 text-white font-semibold text-sm shadow-lg shadow-purple-600/25 hover:shadow-purple-600/40 transition flex items-center justify-center space-x-3 cursor-pointer disabled:opacity-50"
                  >
                    {isStartingAuth ? (
                      <RefreshCw className="w-4 h-4 animate-spin" />
                    ) : (
                      <Mail className="w-4 h-4" />
                    )}
                    <span>Connect to Gmail</span>
                  </button>

                  <div className="text-xs text-gray-400 flex items-center space-x-2">
                    {credentials.configured ? (
                      <span className="flex items-center text-emerald-400">
                        <CheckCircle2 className="w-3.5 h-3.5 mr-1" />
                        Credentials loaded ({credentials.source})
                      </span>
                    ) : (
                      <span className="flex items-center text-amber-400">
                        <AlertCircle className="w-3.5 h-3.5 mr-1" />
                        Google credentials not configured yet
                      </span>
                    )}
                  </div>
                </div>
              )}

              {/* Google Credentials Configuration Collapsible */}
              <div className="pt-4 border-t border-gray-800/80">
                <button
                  type="button"
                  onClick={() => setShowCredForm(!showCredForm)}
                  className="flex items-center justify-between w-full text-xs font-medium text-gray-400 hover:text-gray-200 transition"
                >
                  <span className="flex items-center space-x-1.5">
                    <KeyRound className="w-3.5 h-3.5 text-gray-400" />
                    <span>
                      {credentials.configured
                        ? `Configure / Change Google Cloud Credentials (${credentials.client_id_preview || "configured"})`
                        : "Configure Google Cloud Client ID & Secret"}
                    </span>
                  </span>
                  {showCredForm ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                </button>

                {showCredForm && (
                  <form onSubmit={handleSaveCredentials} className="mt-4 p-4 rounded-xl bg-[#0b0f19] border border-gray-800 space-y-3">
                    <p className="text-xs text-gray-400 leading-relaxed">
                      You can drop a <code className="bg-gray-900 px-1 py-0.5 rounded text-purple-300">credentials.json</code> file into the project root or backend folder, OR paste your Desktop App OAuth credentials below to store them securely in the OS Keychain:
                    </p>

                    <div>
                      <label className="block text-[11px] font-semibold uppercase text-gray-400 mb-1">
                        Client ID
                      </label>
                      <input
                        type="text"
                        value={clientIdInput}
                        onChange={(e) => setClientIdInput(e.target.value)}
                        placeholder="e.g. 123456789-xyz.apps.googleusercontent.com"
                        className="w-full text-xs px-3 py-2 rounded-lg bg-gray-900 border border-gray-700 text-gray-200 focus:outline-none focus:border-purple-500 font-mono"
                      />
                    </div>

                    <div>
                      <label className="block text-[11px] font-semibold uppercase text-gray-400 mb-1">
                        Client Secret
                      </label>
                      <input
                        type="password"
                        value={clientSecretInput}
                        onChange={(e) => setClientSecretInput(e.target.value)}
                        placeholder="GOCSPX-..."
                        className="w-full text-xs px-3 py-2 rounded-lg bg-gray-900 border border-gray-700 text-gray-200 focus:outline-none focus:border-purple-500 font-mono"
                      />
                    </div>

                    {credMsg && (
                      <p className={`text-xs ${credMsg.type === "success" ? "text-emerald-400" : "text-red-400"}`}>
                        {credMsg.text}
                      </p>
                    )}

                    <div className="flex items-center justify-end space-x-2 pt-2">
                      <button
                        type="button"
                        onClick={() => setShowCredForm(false)}
                        className="px-3 py-1.5 rounded-lg text-xs text-gray-400 hover:text-gray-200"
                      >
                        Cancel
                      </button>
                      <button
                        type="submit"
                        disabled={credSaving}
                        className="px-4 py-1.5 rounded-lg text-xs font-semibold bg-purple-600 hover:bg-purple-500 text-white transition disabled:opacity-50"
                      >
                        {credSaving ? "Saving..." : "Save to Keychain"}
                      </button>
                    </div>
                  </form>
                )}
              </div>
            </div>
          </div>
        )}

        {/* Architectural Principles Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-purple-500/10 flex items-center justify-center mb-3">
              <Server className="w-4 h-4 text-purple-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">In-Memory Parsing Only</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              Email bodies are parsed strictly in RAM and deleted immediately. Only extracted financial fields and message IDs are kept.
            </p>
          </div>

          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/10 flex items-center justify-center mb-3">
              <Database className="w-4 h-4 text-emerald-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">SQLCipher Encrypted DB</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              Full AES-256 database encryption at rest. The 256-bit database key is created and guarded by the OS Credential Manager.
            </p>
          </div>

          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-indigo-500/10 flex items-center justify-center mb-3">
              <ShieldCheck className="w-4 h-4 text-indigo-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">Smart Deduplication</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              Bank alerts and merchant receipts for the same transaction are merged on reference ID or amount/date/merchant similarity.
            </p>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-gray-800/80 py-6 text-center text-xs text-gray-500">
        <p>Local-First Payment Email Dashboard &bull; Phase 3: Layered Parser Engine & Deduplication</p>
      </footer>
    </div>
  );
}
