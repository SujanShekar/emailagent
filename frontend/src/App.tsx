import React, { useEffect, useState, useRef, useMemo } from "react";
import { apiFetch } from "./api";
import {
  ShieldCheck,
  Mail,
  KeyRound,
  CheckCircle2,
  AlertCircle,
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
  Search,
  ArrowUpRight,
  Lock,
  Wallet,
  Calendar,
  Landmark,
  TrendingUp,
  AlertTriangle,
  LayoutDashboard,
  History,
  X,
} from "lucide-react";

interface AuthStatus {
  authenticated: boolean;
  status: "idle" | "in_progress" | "connected" | "error";
  auth_mode?: "oauth" | "imap" | "none";
  provider?: string;
  email: string | null;
  error_message: string | null;
  auth_url: string | null;
}

interface CredentialsInfo {
  configured: boolean;
  source?: string;
  client_id_preview?: string;
}

interface ImapCredentialsInfo {
  configured: boolean;
  provider?: string;
  email?: string;
  source?: string;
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
  password_protected_count?: number;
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
  sender_email?: string;
  subject?: string;
  confidence: number;
  verified: boolean;
}

interface BankBalanceItem {
  id: string;
  bank_name: string;
  account_number: string;
  account_type: string | null;
  opening_balance: number | null;
  total_debits: number | null;
  total_credits: number | null;
  closing_balance: number;
  calculated_closing_balance: number | null;
  is_reconciled: boolean | null;
  mismatch: boolean;
  currency: string;
  as_of_date: string | null;
  source_file: string | null;
}

interface BankTotalSummary {
  bank_name: string;
  account_count: number;
  total_closing_balance: number;
  total_debits: number;
  total_credits: number;
  all_reconciled: boolean;
  currency: string;
}

interface BankBalancesResponse {
  summary: {
    account_count: number;
    total_closing_balance: number;
    total_debits: number;
    total_credits: number;
    per_bank_totals: Record<string, BankTotalSummary>;
    all_reconciled: boolean;
    unreconciled_accounts: Array<{
      bank_name: string;
      account_number: string;
      closing_balance: number;
      calculated_closing_balance: number | null;
    }>;
    as_of_date: string | null;
    currency: string;
  };
  items: BankBalanceItem[];
}

interface MutualFundItem {
  id: string;
  fund_name: string;
  amc_name: string | null;
  folio_number: string | null;
  category: string;
  units: number | null;
  nav: number | null;
  invested_value: number | null;
  current_value: number;
  currency: string;
  as_of_date: string | null;
  source_file: string | null;
}

interface MutualFundsResponse {
  summary: {
    holding_count: number;
    total_value: number;
    liquid_value: number;
    other_value: number;
    by_category: Record<string, number>;
    as_of_date: string | null;
    currency: string;
  };
  items: MutualFundItem[];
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

  // Unified IMAP App Password States (Option A)
  const [, setImapInfo] = useState<ImapCredentialsInfo>({ configured: false });
  const [imapProvider, setImapProvider] = useState<"gmail" | "outlook" | "yahoo" | "custom">("gmail");
  const [imapEmail, setImapEmail] = useState("");
  const [imapPassword, setImapPassword] = useState("");
  const [imapServer, setImapServer] = useState("");
  const [imapPort, setImapPort] = useState(993);
  const [imapSaving, setImapSaving] = useState(false);
  const [imapMsg, setImapMsg] = useState<{ type: "success" | "error"; text: string } | null>(null);
  const [activeLoginTab, setActiveLoginTab] = useState<"imap" | "oauth">("imap");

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
    password_protected_count: 0,
  });
  const [pdfPasswordInput, setPdfPasswordInput] = useState("");
  const [pdfPasswordSaving, setPdfPasswordSaving] = useState(false);
  const [pdfPasswordMsg, setPdfPasswordMsg] = useState<string | null>(null);

  const [candidates, setCandidates] = useState<CandidateMessage[]>([]);
  const [transactions, setTransactions] = useState<TransactionItem[]>([]);
  const [activeView, setActiveView] = useState<"overview" | "balances" | "mutual_funds" | "transactions">("overview");
  const [bankBalances, setBankBalances] = useState<BankBalancesResponse | null>(null);
  const [mutualFunds, setMutualFunds] = useState<MutualFundsResponse | null>(null);
  const [balanceSearch, setBalanceSearch] = useState("");
  const [selectedBankFilter, setSelectedBankFilter] = useState<string>("ALL");
  const [onlyMismatches, setOnlyMismatches] = useState(false);
  const [selectedAccountHistory, setSelectedAccountHistory] = useState<{
    account: string;
    bank_name: string;
    items: BankBalanceItem[];
    loading: boolean;
  } | null>(null);
  const [mfSearch, setMfSearch] = useState("");
  const [selectedMfCategory, setSelectedMfCategory] = useState<string>("ALL");
  const [filterMode, setFilterMode] = useState<"raw" | "by_email" | "by_header">("raw");
  const [searchQuery, setSearchQuery] = useState("");
  const [startDate, setStartDate] = useState("");
  const [endDate, setEndDate] = useState("");
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});
  const [showCandidateQueue, setShowCandidateQueue] = useState(false);
  const [isStartingAuth, setIsStartingAuth] = useState(false);
  const [isDisconnecting, setIsDisconnecting] = useState(false);
  const [isTriggeringSync, setIsTriggeringSync] = useState(false);
  const [isProcessingQueue, setIsProcessingQueue] = useState(false);

  const authPollRef = useRef<number | null>(null);
  const syncPollRef = useRef<number | null>(null);

  const toggleGroup = (groupKey: string) => {
    setExpandedGroups((prev) => ({
      ...prev,
      [groupKey]: !prev[groupKey],
    }));
  };

  // Filtered transactions (Date Range + Search query)
  const filteredTransactions = useMemo(() => {
    let list = transactions;

    // 1. Date Range filtering (works in tandem with Raw, By Sender, and By Merchant)
    if (startDate) {
      list = list.filter((t) => (t.date ? t.date >= startDate : true));
    }
    if (endDate) {
      list = list.filter((t) => (t.date ? t.date <= endDate : true));
    }

    // 2. Search query filtering
    if (!searchQuery.trim()) return list;
    const q = searchQuery.toLowerCase().trim();
    return list.filter(
      (t) =>
        t.merchant_name?.toLowerCase().includes(q) ||
        t.sender_email?.toLowerCase().includes(q) ||
        t.subject?.toLowerCase().includes(q) ||
        t.category?.toLowerCase().includes(q) ||
        t.reference_id?.toLowerCase().includes(q) ||
        t.amount.toString().includes(q)
    );
  }, [transactions, startDate, endDate, searchQuery]);

  // Grouped transaction calculations for custom filters
  const groupedTransactions = useMemo(() => {
    if (filterMode === "raw") return [];

    const groups: Record<
      string,
      {
        key: string;
        title: string;
        subtitle: string;
        totalAmount: number;
        currency: string;
        items: TransactionItem[];
      }
    > = {};

    filteredTransactions.forEach((tx) => {
      let groupKey = "";
      let title = "";
      let subtitle = "";

      if (filterMode === "by_email") {
        groupKey = (tx.sender_email || "unknown@sender").toLowerCase().trim();
        title = groupKey;
        subtitle = `${tx.merchant_name} (${tx.category})`;
      } else {
        // filterMode === "by_header" (groups by Header / Merchant)
        groupKey = (tx.merchant_name || tx.subject || "General").toLowerCase().trim();
        title = tx.merchant_name || "Merchant";
        subtitle = tx.subject || tx.sender_email || "Header / Alert";
      }

      if (!groups[groupKey]) {
        groups[groupKey] = {
          key: groupKey,
          title,
          subtitle,
          totalAmount: 0,
          currency: tx.currency || "INR",
          items: [],
        };
      }
      groups[groupKey].totalAmount += tx.amount;
      groups[groupKey].items.push(tx);
    });

    return Object.values(groups).sort((a, b) => b.totalAmount - a.totalAmount);
  }, [filteredTransactions, filterMode]);

  // Summary Metrics (reacts to date range & search filter)
  const metrics = useMemo(() => {
    const list = filteredTransactions;
    const total = list.reduce((acc, t) => acc + t.amount, 0);
    const avg = list.length > 0 ? total / list.length : 0;
    const mainCurrency = list[0]?.currency || transactions[0]?.currency || "INR";
    const subCount = list.filter((t) => t.category?.toLowerCase().includes("sub")).length;

    return {
      total,
      avg,
      mainCurrency,
      subCount,
      count: list.length,
    };
  }, [filteredTransactions, transactions]);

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

  const fetchImapCredentials = async () => {
    try {
      const res = await apiFetch("/api/auth/imap/credentials");
      if (res.ok) {
        const data: ImapCredentialsInfo = await res.json();
        setImapInfo(data);
      }
    } catch (err) {
      console.error("Failed to fetch IMAP credentials info", err);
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
      const res = await apiFetch("/api/sync/candidates?limit=50");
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
      const res = await apiFetch("/api/parse/transactions?limit=250");
      if (res.ok) {
        const data = await res.json();
        setTransactions(data.items || []);
      }
    } catch (err) {
      console.error("Failed to fetch transactions", err);
    }
  };

  const fetchBankBalances = async () => {
    try {
      const res = await apiFetch("/api/finance/balances");
      if (res.ok) {
        const data: BankBalancesResponse = await res.json();
        setBankBalances(data);
      }
    } catch (err) {
      console.error("Failed to fetch bank balances", err);
    }
  };

  const fetchMutualFunds = async () => {
    try {
      const res = await apiFetch("/api/finance/mutual-funds");
      if (res.ok) {
        const data: MutualFundsResponse = await res.json();
        setMutualFunds(data);
      }
    } catch (err) {
      console.error("Failed to fetch mutual funds", err);
    }
  };

  const fetchAccountHistory = async (account: string, bankName: string) => {
    if (
      selectedAccountHistory &&
      selectedAccountHistory.account === account &&
      selectedAccountHistory.bank_name === bankName
    ) {
      setSelectedAccountHistory(null);
      return;
    }
    setSelectedAccountHistory({ account, bank_name: bankName, items: [], loading: true });
    try {
      const params = new URLSearchParams({ account, bank_name: bankName });
      const res = await apiFetch(`/api/finance/balances/history?${params.toString()}`);
      if (res.ok) {
        const data = await res.json();
        setSelectedAccountHistory({
          account,
          bank_name: bankName,
          items: data.items || [],
          loading: false,
        });
      } else {
        setSelectedAccountHistory((prev) => (prev ? { ...prev, loading: false } : null));
      }
    } catch {
      setSelectedAccountHistory((prev) => (prev ? { ...prev, loading: false } : null));
    }
  };

  const filteredBalances = useMemo(() => {
    const items = bankBalances?.items || [];
    const q = balanceSearch.trim().toLowerCase();
    return items.filter((b) => {
      if (selectedBankFilter !== "ALL" && b.bank_name !== selectedBankFilter) return false;
      if (onlyMismatches && !b.mismatch) return false;
      if (!q) return true;
      return (
        b.bank_name.toLowerCase().includes(q) ||
        b.account_number.toLowerCase().includes(q) ||
        (b.account_type || "").toLowerCase().includes(q) ||
        (b.source_file || "").toLowerCase().includes(q)
      );
    });
  }, [bankBalances, balanceSearch, selectedBankFilter, onlyMismatches]);

  const filteredMutualFunds = useMemo(() => {
    const items = mutualFunds?.items || [];
    const q = mfSearch.trim().toLowerCase();
    return items.filter((h) => {
      if (selectedMfCategory !== "ALL" && h.category !== selectedMfCategory) return false;
      if (!q) return true;
      return (
        h.fund_name.toLowerCase().includes(q) ||
        (h.amc_name || "").toLowerCase().includes(q) ||
        (h.folio_number || "").toLowerCase().includes(q) ||
        h.category.toLowerCase().includes(q) ||
        (h.source_file || "").toLowerCase().includes(q)
      );
    });
  }, [mutualFunds, mfSearch, selectedMfCategory]);

  useEffect(() => {
    fetchAuthStatus();
    fetchCredentials();
    fetchImapCredentials();
    fetchSyncStatus();
    fetchParseStats();
    fetchCandidates();
    fetchTransactions();
    fetchBankBalances();
    fetchMutualFunds();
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
        await fetchBankBalances();
        await fetchMutualFunds();
      }, 3000);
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

  const handleSaveImap = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!imapEmail.trim() || !imapPassword.trim()) {
      setImapMsg({ type: "error", text: "Please enter your email and app password." });
      return;
    }

    setImapSaving(true);
    setImapMsg(null);
    try {
      const res = await apiFetch("/api/auth/imap/credentials", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          provider: imapProvider,
          email: imapEmail.trim(),
          password: imapPassword.trim(),
          server: imapProvider === "custom" ? imapServer.trim() : undefined,
          port: Number(imapPort) || 993,
        }),
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to verify IMAP credentials");

      setImapMsg({ type: "success", text: data.message || "Connected successfully via read-only IMAP!" });
      setImapPassword("");
      await fetchAuthStatus();
      await fetchImapCredentials();
      await fetchSyncStatus();
    } catch (err: any) {
      setImapMsg({ type: "error", text: err.message });
    } finally {
      setImapSaving(false);
    }
  };

  const handleDisconnect = async () => {
    if (!window.confirm("Are you sure you want to disconnect? This will revoke access and remove secrets from your OS keychain.")) {
      return;
    }
    setIsDisconnecting(true);
    try {
      await apiFetch("/api/auth/google/disconnect", { method: "POST" });
      await apiFetch("/api/auth/imap/credentials", { method: "DELETE" });
      await fetchAuthStatus();
      await fetchSyncStatus();
      await fetchParseStats();
      await fetchImapCredentials();
      setCandidates([]);
      setTransactions([]);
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
      await fetchBankBalances();
      await fetchMutualFunds();
    } catch (err) {
      console.error("Failed to trigger parsing", err);
    } finally {
      setIsProcessingQueue(false);
    }
  };

  const handleAddPdfPassword = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!pdfPasswordInput.trim()) return;
    setPdfPasswordSaving(true);
    setPdfPasswordMsg(null);
    try {
      const res = await apiFetch("/api/auth/pdf-passwords", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ password: pdfPasswordInput.trim() }),
      });
      if (res.ok) {
        const data = await res.json();
        setPdfPasswordInput("");
        setPdfPasswordMsg(data.message || "Password saved and items requeued.");
        await fetchParseStats();
        await fetchCandidates();
      } else {
        const err = await res.json().catch(() => ({}));
        setPdfPasswordMsg(err.detail || "Failed to save PDF password.");
      }
    } catch {
      setPdfPasswordMsg("Network error saving PDF password.");
    } finally {
      setPdfPasswordSaving(false);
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

  const getMerchantBadge = (name: string) => {
    const n = (name || "").toLowerCase();
    if (n.includes("uber")) {
      return { letter: "U", bg: "bg-zinc-800 text-white border-zinc-700" };
    }
    if (n.includes("swiggy")) {
      return { letter: "S", bg: "bg-orange-500/15 text-orange-400 border-orange-500/20" };
    }
    if (n.includes("spotify")) {
      return { letter: "♫", bg: "bg-emerald-500/15 text-emerald-400 border-emerald-500/20" };
    }
    if (n.includes("act") || n.includes("fiber")) {
      return { letter: "A", bg: "bg-blue-500/15 text-blue-400 border-blue-500/20" };
    }
    return { letter: name.charAt(0).toUpperCase() || "M", bg: "bg-indigo-500/15 text-indigo-400 border-indigo-500/20" };
  };

  return (
    <div className="min-h-screen app-bg text-zinc-100 flex flex-col font-sans selection:bg-blue-500/30">
      {/* Sleek Top Navigation Bar */}
      <header className="sticky top-0 z-50 border-b border-white/[0.12] bg-[#222a3d]/95 backdrop-blur-xl transition-all">
        <div className="max-w-7xl mx-auto px-6 h-16 flex items-center justify-between">
          {/* Logo & Brand */}
          <div className="flex items-center space-x-3">
            <div className="flex items-center justify-center w-8 h-8 rounded-xl bg-blue-600/20 text-blue-400 border border-blue-500/30">
              <Receipt className="w-4 h-4" />
            </div>
            <div className="flex items-center space-x-2">
              <span className="font-bold text-sm tracking-tight text-white font-sans">
                EmailAgent
              </span>
              <span className="text-[10px] uppercase font-mono px-1.5 py-0.5 rounded-md bg-white/[0.06] text-zinc-400 border border-white/[0.08]">
                Local
              </span>
            </div>
          </div>

          {/* System Status Indicators (Pills) */}
          <div className="hidden md:flex items-center space-x-2 text-[11px]">
            <div className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-white/[0.03] border border-white/[0.08] text-zinc-300">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
              <span>Localhost</span>
            </div>
            <div className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-white/[0.03] border border-white/[0.08] text-zinc-400">
              <Lock className="w-3 h-3 text-blue-400" />
              <span>Encrypted</span>
            </div>
            <div className="flex items-center space-x-1.5 px-3 py-1 rounded-full bg-white/[0.03] border border-white/[0.08] text-zinc-400">
              <ShieldCheck className="w-3 h-3 text-purple-400" />
              <span>Keychain</span>
            </div>
          </div>

          {/* Header Action Right */}
          <div className="flex items-center space-x-3">
            {authStatus.authenticated ? (
              <div className="flex items-center space-x-2">
                <div className="flex items-center space-x-2 px-3 py-1 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-emerald-400 text-xs">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                  <span className="font-medium max-w-[140px] truncate">{authStatus.email}</span>
                  <span className="text-[10px] uppercase tracking-wider text-emerald-500 font-mono font-semibold">
                    {authStatus.provider || "Mail"}
                  </span>
                </div>
                <button
                  onClick={handleDisconnect}
                  disabled={isDisconnecting}
                  className="p-2 rounded-xl bg-white/[0.04] hover:bg-red-500/10 hover:text-red-400 text-zinc-400 border border-white/[0.08] hover:border-red-500/20 cursor-pointer"
                  title="Disconnect Mailbox"
                >
                  <LogOut className="w-3.5 h-3.5" />
                </button>
              </div>
            ) : (
              <div className="flex items-center space-x-1.5 text-xs text-zinc-400">
                <span className="inline-block w-2 h-2 rounded-full bg-amber-400/80" />
                <span>Ready</span>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-6 py-7 flex flex-col space-y-6">
        {/* Connected Dashboard View */}
        {authStatus.authenticated ? (
          <div className="flex flex-col lg:flex-row gap-6 items-start">
            {/* Persistent Left Navigation Sidebar */}
            <aside className="w-full lg:w-64 shrink-0 space-y-4 lg:sticky lg:top-20">
              <nav className="p-2.5 rounded-2xl bg-[#232d43] border border-white/[0.12] flex lg:flex-col gap-1.5 overflow-x-auto">
                <button
                  type="button"
                  onClick={() => setActiveView("overview")}
                  className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center justify-between whitespace-nowrap cursor-pointer ${
                    activeView === "overview"
                      ? "bg-blue-600 text-white"
                      : "text-zinc-300 hover:bg-white/[0.06] hover:text-white"
                  }`}
                >
                  <span className="flex items-center space-x-2.5">
                    <LayoutDashboard className="w-4 h-4" />
                    <span>Overview</span>
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveView("balances")}
                  className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center justify-between whitespace-nowrap cursor-pointer ${
                    activeView === "balances"
                      ? "bg-blue-600 text-white"
                      : "text-zinc-300 hover:bg-white/[0.06] hover:text-white"
                  }`}
                >
                  <span className="flex items-center space-x-2.5">
                    <Landmark className="w-4 h-4" />
                    <span>Bank Balances</span>
                  </span>
                  <span className="flex items-center space-x-1.5">
                    {bankBalances && !bankBalances.summary.all_reconciled && (
                      <span className="w-2 h-2 rounded-full bg-rose-400" title="Mismatch detected" />
                    )}
                    <span className="px-2 py-0.5 rounded-full bg-white/15 text-[10px] font-mono">
                      {bankBalances?.summary.account_count ?? 0}
                    </span>
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveView("mutual_funds")}
                  className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center justify-between whitespace-nowrap cursor-pointer ${
                    activeView === "mutual_funds"
                      ? "bg-blue-600 text-white"
                      : "text-zinc-300 hover:bg-white/[0.06] hover:text-white"
                  }`}
                >
                  <span className="flex items-center space-x-2.5">
                    <TrendingUp className="w-4 h-4" />
                    <span>Mutual Funds</span>
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-white/15 text-[10px] font-mono">
                    {mutualFunds?.summary.holding_count ?? 0}
                  </span>
                </button>

                <button
                  type="button"
                  onClick={() => setActiveView("transactions")}
                  className={`px-3.5 py-2.5 rounded-xl text-xs font-semibold flex items-center justify-between whitespace-nowrap cursor-pointer ${
                    activeView === "transactions"
                      ? "bg-blue-600 text-white"
                      : "text-zinc-400 hover:bg-white/[0.06] hover:text-zinc-200"
                  }`}
                >
                  <span className="flex items-center space-x-2.5">
                    <Receipt className="w-4 h-4" />
                    <span>Transactions</span>
                  </span>
                  <span className="px-2 py-0.5 rounded-full bg-white/10 text-[10px] font-mono">
                    {transactions.length}
                  </span>
                </button>
              </nav>

              {/* Sync & Queue Control Panel */}
              <div className="p-4 rounded-2xl bg-[#232d43] border border-white/[0.12] space-y-3">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="text-zinc-400 uppercase tracking-wider font-semibold">Mailbox Sync</span>
                  <span className="text-emerald-400 font-medium capitalize">{syncStatus.activity}</span>
                </div>
                <div className="text-[11px] text-zinc-400">
                  {parseStats.completed_count} / {parseStats.total_candidates} emails processed
                </div>
                <div className="flex flex-col gap-2">
                  <button
                    onClick={handleProcessQueue}
                    disabled={isProcessingQueue || parseStats.pending_count === 0}
                    className="w-full px-3 py-2 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs flex items-center justify-center space-x-2 disabled:opacity-40 cursor-pointer"
                  >
                    <Sparkles className="w-3.5 h-3.5" />
                    <span>{isProcessingQueue ? "Parsing..." : `Parse Queue (${parseStats.pending_count})`}</span>
                  </button>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      onClick={handleTriggerSync}
                      disabled={isTriggeringSync || syncStatus.activity !== "idle"}
                      className="px-2.5 py-2 rounded-xl bg-white/[0.06] hover:bg-white/[0.1] text-zinc-200 text-xs font-medium border border-white/[0.08] flex items-center justify-center space-x-1.5 disabled:opacity-40 cursor-pointer"
                    >
                      <RefreshCw className="w-3.5 h-3.5" />
                      <span>{syncStatus.activity === "idle" ? "Sync" : "Scanning..."}</span>
                    </button>
                    <button
                      onClick={handleTriggerBackfill}
                      disabled={isTriggeringSync || syncStatus.activity !== "idle"}
                      className="px-2.5 py-2 rounded-xl bg-white/[0.03] hover:bg-white/[0.06] text-zinc-300 text-xs font-medium border border-white/[0.06] disabled:opacity-40 cursor-pointer"
                      title="Deep search past months"
                    >
                      <span>Backfill</span>
                    </button>
                  </div>
                </div>
              </div>
            </aside>

            {/* Main Content Area */}
            <div className="flex-1 min-w-0 space-y-6">
              {/* View Title Header */}
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 px-1">
                <div>
                  <h1 className="text-xl font-bold tracking-tight text-white font-sans">
                    {activeView === "overview"
                      ? "Treasury Overview"
                      : activeView === "balances"
                      ? "Bank Balances"
                      : activeView === "mutual_funds"
                      ? "Mutual Funds"
                      : "Transactions"}
                  </h1>
                  <p className="text-xs text-zinc-400">
                    {activeView === "overview"
                      ? "Actual bank balances, mutual fund valuations, and reconciliation health"
                      : activeView === "balances"
                      ? "Latest snapshot per account • Click any row to view balance history"
                      : activeView === "mutual_funds"
                      ? "Liquid assets, other funds, and portfolio valuation"
                      : "Parsed receipts and subscriptions"}
                  </p>
                </div>
              </div>

            {(parseStats.password_protected_count ?? 0) > 0 && (
              <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-4 rounded-2xl bg-amber-500/10 border border-amber-500/25">
                <div className="flex items-center space-x-3">
                  <Lock className="w-4 h-4 text-amber-400 shrink-0" />
                  <div className="text-xs">
                    <span className="font-semibold text-amber-200">
                      {parseStats.password_protected_count} password-protected PDF
                      {parseStats.password_protected_count === 1 ? "" : "s"}
                    </span>
                    <span className="text-zinc-300 ml-1.5">
                      Add the statement password to store it in the OS keychain and reprocess.
                    </span>
                    {pdfPasswordMsg && (
                      <div className="text-[11px] text-emerald-300 mt-1">{pdfPasswordMsg}</div>
                    )}
                  </div>
                </div>
                <form onSubmit={handleAddPdfPassword} className="flex items-center space-x-2">
                  <input
                    type="password"
                    value={pdfPasswordInput}
                    onChange={(e) => setPdfPasswordInput(e.target.value)}
                    placeholder="PDF password"
                    className="px-3 py-1.5 rounded-lg bg-[#182032] border border-white/[0.12] text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-amber-400"
                  />
                  <button
                    type="submit"
                    disabled={pdfPasswordSaving || !pdfPasswordInput.trim()}
                    className="px-3 py-1.5 rounded-lg bg-amber-500 hover:bg-amber-400 text-zinc-950 font-semibold text-xs transition disabled:opacity-40 cursor-pointer"
                  >
                    {pdfPasswordSaving ? "Saving..." : "Unlock"}
                  </button>
                </form>
              </div>
            )}

            {activeView === "overview" && (
              <div className="space-y-6">
                {/* Top Treasury Summary Cards */}
                <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
                  <button
                    type="button"
                    onClick={() => setActiveView("balances")}
                    className="text-left rounded-2xl bg-[#232d43] border border-white/[0.12] hover:border-blue-400/50 p-5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                        Actual Bank Balance
                      </span>
                      <Landmark className="w-4 h-4 text-blue-400" />
                    </div>
                    <div className="text-2xl font-bold text-white font-mono tracking-tight mt-2">
                      {bankBalances?.summary.currency || "INR"}{" "}
                      {(bankBalances?.summary.total_closing_balance ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      {bankBalances?.summary.account_count ?? 0} accounts
                      {bankBalances?.summary.as_of_date ? ` • As of ${bankBalances.summary.as_of_date}` : ""}
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setSelectedMfCategory("Liquid");
                      setActiveView("mutual_funds");
                    }}
                    className="text-left rounded-2xl bg-[#232d43] border border-white/[0.12] hover:border-emerald-400/50 p-5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                        Liquid Mutual Funds
                      </span>
                      <TrendingUp className="w-4 h-4 text-emerald-400" />
                    </div>
                    <div className="text-2xl font-bold text-emerald-300 font-mono tracking-tight mt-2">
                      {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.liquid_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      Liquid / Overnight / Money Market
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setSelectedMfCategory("ALL");
                      setActiveView("mutual_funds");
                    }}
                    className="text-left rounded-2xl bg-[#232d43] border border-white/[0.12] hover:border-indigo-400/50 p-5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                        Total Mutual Funds
                      </span>
                      <TrendingUp className="w-4 h-4 text-indigo-400" />
                    </div>
                    <div className="text-2xl font-bold text-white font-mono tracking-tight mt-2">
                      {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.total_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      Other: {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.other_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                  </button>

                  <button
                    type="button"
                    onClick={() => {
                      setOnlyMismatches(bankBalances ? !bankBalances.summary.all_reconciled : false);
                      setActiveView("balances");
                    }}
                    className="text-left rounded-2xl bg-[#232d43] border border-white/[0.12] hover:border-white/30 p-5 cursor-pointer"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                        Reconciliation Health
                      </span>
                      {bankBalances?.summary.all_reconciled !== false ? (
                        <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                      ) : (
                        <AlertTriangle className="w-4 h-4 text-rose-400" />
                      )}
                    </div>
                    <div className="mt-2">
                      {bankBalances?.summary.all_reconciled !== false ? (
                        <span className="text-xl font-bold text-emerald-300">All Reconciled</span>
                      ) : (
                        <span className="text-xl font-bold text-rose-300">
                          {bankBalances.summary.unreconciled_accounts.length} Mismatch
                        </span>
                      )}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      {bankBalances && bankBalances.summary.unreconciled_accounts.length > 0
                        ? bankBalances.summary.unreconciled_accounts
                            .map((u) => `${u.bank_name} ${u.account_number}`)
                            .join(", ")
                        : "Opening + Credits − Debits matches Closing"}
                    </div>
                  </button>
                </div>

                {/* Two-Column Breakdown: Banks + Mutual Funds */}
                <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                  {/* Banks Quick Summary */}
                  <div className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-2">
                        <Landmark className="w-4 h-4 text-blue-400" />
                        <h2 className="text-sm font-bold text-white">Balances by Bank</h2>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveView("balances")}
                        className="text-xs text-blue-400 hover:underline cursor-pointer"
                      >
                        View all →
                      </button>
                    </div>
                    {!bankBalances || bankBalances.items.length === 0 ? (
                      <p className="text-xs text-zinc-400 py-6 text-center">
                        No bank balances extracted yet. Sync or parse your queue.
                      </p>
                    ) : (
                      <div className="divide-y divide-white/[0.06]">
                        {Object.values(bankBalances.summary.per_bank_totals).map((b) => (
                          <button
                            key={b.bank_name}
                            type="button"
                            onClick={() => {
                              setSelectedBankFilter(b.bank_name);
                              setActiveView("balances");
                            }}
                            className="w-full py-3 flex items-center justify-between text-left hover:bg-white/[0.02] px-2 rounded-lg cursor-pointer"
                          >
                            <div>
                              <div className="text-sm font-semibold text-white flex items-center space-x-2">
                                <span>{b.bank_name}</span>
                                {!b.all_reconciled && (
                                  <span className="px-1.5 py-0.5 rounded bg-rose-500/20 text-rose-300 text-[10px]">
                                    Mismatch
                                  </span>
                                )}
                              </div>
                              <div className="text-[11px] text-zinc-400">
                                {b.account_count} {b.account_count === 1 ? "account" : "accounts"}
                              </div>
                            </div>
                            <div className="text-sm font-mono font-bold text-white">
                              {b.currency}{" "}
                              {b.total_closing_balance.toLocaleString(undefined, {
                                minimumFractionDigits: 2,
                                maximumFractionDigits: 2,
                              })}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Mutual Funds Quick Summary */}
                  <div className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 space-y-4">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-2">
                        <TrendingUp className="w-4 h-4 text-emerald-400" />
                        <h2 className="text-sm font-bold text-white">Mutual Funds by Category</h2>
                      </div>
                      <button
                        type="button"
                        onClick={() => setActiveView("mutual_funds")}
                        className="text-xs text-blue-400 hover:underline cursor-pointer"
                      >
                        View all →
                      </button>
                    </div>
                    {!mutualFunds || mutualFunds.items.length === 0 ? (
                      <p className="text-xs text-zinc-400 py-6 text-center">
                        No mutual fund valuations extracted yet. Sync or parse your queue.
                      </p>
                    ) : (
                      <div className="divide-y divide-white/[0.06]">
                        {Object.entries(mutualFunds.summary.by_category).map(([cat, val]) => (
                          <button
                            key={cat}
                            type="button"
                            onClick={() => {
                              setSelectedMfCategory(cat);
                              setActiveView("mutual_funds");
                            }}
                            className="w-full py-3 flex items-center justify-between text-left hover:bg-white/[0.02] px-2 rounded-lg cursor-pointer"
                          >
                            <div className="flex items-center space-x-2">
                              <span
                                className={`px-2 py-0.5 rounded-full text-[11px] font-semibold border ${
                                  cat === "Liquid"
                                    ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                                    : "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
                                }`}
                              >
                                {cat}
                              </span>
                            </div>
                            <div className="text-sm font-mono font-bold text-white">
                              {mutualFunds.summary.currency}{" "}
                              {val.toLocaleString(undefined, {
                                minimumFractionDigits: 2,
                                maximumFractionDigits: 2,
                              })}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            )}

            {activeView === "transactions" && (
              <>
            {/* Doss-Style 4 Metric Cards */}
            <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Total Spend */}
              <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5 relative overflow-hidden group hover:border-white/[0.15] transition">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                    Total Spend
                  </span>
                  <div className="w-7 h-7 rounded-lg bg-blue-500/10 text-blue-400 flex items-center justify-center border border-blue-500/20">
                    <Wallet className="w-3.5 h-3.5" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-white font-mono tracking-tight">
                  {metrics.mainCurrency}{" "}
                  {metrics.total.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </div>
                <div className="text-[11px] text-zinc-400 mt-1">
                  <span className="text-emerald-400 font-semibold">{transactions.length}</span> receipts verified
                </div>
              </div>

              {/* Pending Queue */}
              <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5 relative overflow-hidden group hover:border-white/[0.15] transition">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                    Candidate Queue
                  </span>
                  <div className="w-7 h-7 rounded-lg bg-amber-500/10 text-amber-400 flex items-center justify-center border border-amber-500/20">
                    <Layers className="w-3.5 h-3.5" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-amber-400 font-mono tracking-tight">
                  {parseStats.pending_count}
                </div>
                <div className="text-[11px] text-zinc-400 mt-1">
                  <span>{parseStats.completed_count} / {parseStats.total_candidates} processed</span>
                </div>
              </div>

              {/* Average Bill */}
              <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5 relative overflow-hidden group hover:border-white/[0.15] transition">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                    Average Bill
                  </span>
                  <div className="w-7 h-7 rounded-lg bg-indigo-500/10 text-indigo-400 flex items-center justify-center border border-indigo-500/20">
                    <Calendar className="w-3.5 h-3.5" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-white font-mono tracking-tight">
                  {metrics.mainCurrency}{" "}
                  {metrics.avg.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                </div>
                <div className="text-[11px] text-zinc-400 mt-1">
                  <span className="text-blue-400 font-semibold">{metrics.subCount}</span> recurring
                </div>
              </div>

              {/* Pipeline Engine */}
              <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5 relative overflow-hidden group hover:border-white/[0.15] transition">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                    Sync Engine
                  </span>
                  <div className="w-7 h-7 rounded-lg bg-purple-500/10 text-purple-400 flex items-center justify-center border border-purple-500/20">
                    <Clock className="w-3.5 h-3.5" />
                  </div>
                </div>
                <div className="text-xl font-bold text-white capitalize flex items-center space-x-1.5 mt-0.5">
                  <span className="w-2 h-2 rounded-full bg-emerald-400" />
                  <span>{syncStatus.activity}</span>
                </div>
                <div className="text-[11px] text-zinc-400 truncate mt-1">
                  {syncStatus.progress_message || "10-min interval"}
                </div>
              </div>
            </div>

            {/* Financial Ledger Section (Doss-Styled Filter & Data Table) */}
            <div className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 sm:p-7 shadow-[0_12px_40px_rgba(0,0,0,0.3)] backdrop-blur-xl">
              {/* Header with Search & Segmented Pill Controls */}
              <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4 mb-6">
                <div>
                  <div className="flex items-center space-x-2.5">
                    <Receipt className="w-4 h-4 text-blue-400" />
                    <h2 className="text-base font-bold text-white tracking-tight">
                      Records
                    </h2>
                    <span className="text-xs px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300 font-mono">
                      {filteredTransactions.length}
                    </span>
                  </div>
                </div>

                <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-3">
                  {/* Search Input Bar */}
                  <div className="relative">
                    <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Search merchant, email, ID..."
                      className="w-full sm:w-64 text-xs pl-8 pr-3 py-1.5 rounded-xl bg-white/[0.04] border border-white/[0.08] text-zinc-200 placeholder-zinc-500 focus:outline-none focus:border-blue-500 transition font-sans"
                    />
                    {searchQuery && (
                      <button
                        onClick={() => setSearchQuery("")}
                        className="text-[10px] text-zinc-400 hover:text-white absolute right-2.5 top-1/2 -translate-y-1/2"
                      >
                        ✕
                      </button>
                    )}
                  </div>

                  {/* Doss Segmented Pill Switcher */}
                  <div className="flex items-center space-x-1 p-1 rounded-xl bg-white/[0.04] border border-white/[0.08] text-xs">
                    <button
                      onClick={() => setFilterMode("raw")}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                        filterMode === "raw"
                          ? "bg-white text-zinc-950 font-semibold shadow-sm"
                          : "text-zinc-400 hover:text-white"
                      }`}
                    >
                      Raw
                    </button>
                    <button
                      onClick={() => setFilterMode("by_email")}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                        filterMode === "by_email"
                          ? "bg-white text-zinc-950 font-semibold shadow-sm"
                          : "text-zinc-400 hover:text-white"
                      }`}
                    >
                      By Sender
                    </button>
                    <button
                      onClick={() => setFilterMode("by_header")}
                      className={`px-3 py-1.5 rounded-lg text-xs font-medium transition cursor-pointer ${
                        filterMode === "by_header"
                          ? "bg-white text-zinc-950 font-semibold shadow-sm"
                          : "text-zinc-400 hover:text-white"
                      }`}
                    >
                      By Merchant
                    </button>
                  </div>
                </div>
              </div>

              {/* Dedicated Date Range Filter Bar (Works in tandem with Raw / By Sender / By Merchant) */}
              <div className="flex flex-wrap items-center justify-between gap-3 p-3 mb-6 rounded-2xl bg-[#1c2438] border border-white/[0.08] text-xs">
                <div className="flex flex-wrap items-center gap-2.5">
                  <div className="flex items-center space-x-2 text-zinc-300">
                    <Calendar className="w-3.5 h-3.5 text-blue-400" />
                    <span className="text-[10px] uppercase font-semibold tracking-wider text-zinc-400">
                      Date Range
                    </span>
                  </div>

                  <div className="flex items-center space-x-1.5">
                    <span className="text-[10px] text-zinc-400">From</span>
                    <input
                      type="date"
                      value={startDate}
                      onChange={(e) => setStartDate(e.target.value)}
                      className="text-[10px] px-2.5 py-1.5 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 focus:outline-none focus:border-blue-500 font-mono transition"
                    />
                    <span className="text-[10px] text-zinc-400">To</span>
                    <input
                      type="date"
                      value={endDate}
                      onChange={(e) => setEndDate(e.target.value)}
                      className="text-[10px] px-2.5 py-1.5 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 focus:outline-none focus:border-blue-500 font-mono transition"
                    />
                  </div>
                </div>

                {/* Quick Presets & Reset */}
                <div className="flex items-center space-x-1.5">
                  <button
                    onClick={() => {
                      setStartDate("");
                      setEndDate("");
                    }}
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-medium transition cursor-pointer ${
                      !startDate && !endDate
                        ? "bg-blue-600 text-white"
                        : "bg-white/[0.04] text-zinc-400 hover:text-white border border-white/[0.08]"
                    }`}
                  >
                    All
                  </button>
                  <button
                    onClick={() => {
                      const d = new Date();
                      const end = d.toISOString().slice(0, 10);
                      d.setDate(d.getDate() - 30);
                      setStartDate(d.toISOString().slice(0, 10));
                      setEndDate(end);
                    }}
                    className="px-2.5 py-1 rounded-lg text-[10px] font-medium bg-white/[0.04] text-zinc-400 hover:text-white border border-white/[0.08] transition cursor-pointer"
                  >
                    30D
                  </button>
                  <button
                    onClick={() => {
                      setStartDate("2026-01-01");
                      setEndDate("2026-12-31");
                    }}
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-medium transition cursor-pointer ${
                      startDate === "2026-01-01" && endDate === "2026-12-31"
                        ? "bg-blue-600 text-white"
                        : "bg-white/[0.04] text-zinc-400 hover:text-white border border-white/[0.08]"
                    }`}
                  >
                    2026
                  </button>
                  <button
                    onClick={() => {
                      setStartDate("2025-01-01");
                      setEndDate("2025-12-31");
                    }}
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-medium transition cursor-pointer ${
                      startDate === "2025-01-01" && endDate === "2025-12-31"
                        ? "bg-blue-600 text-white"
                        : "bg-white/[0.04] text-zinc-400 hover:text-white border border-white/[0.08]"
                    }`}
                  >
                    2025
                  </button>
                  <button
                    onClick={() => {
                      setStartDate("2024-01-01");
                      setEndDate("2024-12-31");
                    }}
                    className={`px-2.5 py-1 rounded-lg text-[10px] font-medium transition cursor-pointer ${
                      startDate === "2024-01-01" && endDate === "2024-12-31"
                        ? "bg-blue-600 text-white"
                        : "bg-white/[0.04] text-zinc-400 hover:text-white border border-white/[0.08]"
                    }`}
                  >
                    2024
                  </button>

                  {(startDate || endDate) && (
                    <button
                      onClick={() => {
                        setStartDate("");
                        setEndDate("");
                      }}
                      className="px-2.5 py-1 rounded-lg text-[10px] font-medium text-red-400 hover:text-red-300 bg-red-500/10 border border-red-500/20 transition cursor-pointer flex items-center space-x-1"
                      title="Reset date filter"
                    >
                      <span>Reset</span>
                      <span>✕</span>
                    </button>
                  )}
                </div>
              </div>

              {filteredTransactions.length === 0 ? (
                <div className="text-center py-12 border border-dashed border-white/[0.08] rounded-2xl text-zinc-500 text-xs">
                  <Receipt className="w-8 h-8 text-zinc-600 mx-auto mb-2" />
                  <p className="font-semibold text-zinc-300">No records found</p>
                  <p className="mt-1 text-zinc-500">
                    {transactions.length === 0
                      ? "Sync mailbox or parse queue to load transactions."
                      : startDate || endDate
                      ? "No records found within the selected date range. Try widening the dates or clicking Reset."
                      : "Try adjusting your search filter."}
                  </p>
                </div>
              ) : filterMode === "raw" ? (
                /* 1. RAW STREAM VIEW (Doss Minimalist High-Density Table) */
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="border-b border-white/[0.08] text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                        <th className="pb-3 px-3 font-semibold">Merchant</th>
                        <th className="pb-3 px-3 font-semibold">Sender Email</th>
                        <th className="pb-3 px-3 font-semibold">Amount</th>
                        <th className="pb-3 px-3 font-semibold">Date</th>
                        <th className="pb-3 px-3 font-semibold">Category</th>
                        <th className="pb-3 px-3 font-semibold">Reference ID</th>
                        <th className="pb-3 px-3 font-semibold text-right">Confidence</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.04]">
                      {filteredTransactions.map((t) => {
                        const badge = getMerchantBadge(t.merchant_name);
                        return (
                          <tr key={t.id} className="hover:bg-white/[0.02] transition-colors group">
                            {/* Merchant with Avatar */}
                            <td className="py-3 px-3">
                              <div className="flex items-center space-x-2.5">
                                <div
                                  className={`w-6 h-6 rounded-lg flex items-center justify-center font-bold text-[11px] border ${badge.bg}`}
                                >
                                  {badge.letter}
                                </div>
                                <span className="font-semibold text-white">{t.merchant_name}</span>
                              </div>
                            </td>

                            {/* Sender Email */}
                            <td className="py-3 px-3 text-zinc-400 font-mono text-[11px] truncate max-w-[160px]">
                              {t.sender_email || "—"}
                            </td>

                            {/* Amount */}
                            <td className="py-3 px-3 font-mono font-semibold text-emerald-400 text-sm">
                              {t.currency}{" "}
                              {t.amount.toLocaleString(undefined, {
                                minimumFractionDigits: 2,
                                maximumFractionDigits: 2,
                              })}
                            </td>

                            {/* Date */}
                            <td className="py-3 px-3 text-zinc-400 font-mono text-[11px]">{t.date}</td>

                            {/* Category Badge */}
                            <td className="py-3 px-3">
                              <span className="px-2 py-0.5 rounded-full text-[10px] bg-blue-500/10 text-blue-300 border border-blue-500/20 font-medium">
                                {t.category}
                              </span>
                            </td>

                            {/* Reference ID */}
                            <td className="py-3 px-3 font-mono text-zinc-400 text-[11px] truncate max-w-[140px]">
                              {t.reference_id || "—"}
                            </td>

                            {/* Confidence Badge */}
                            <td className="py-3 px-3 text-right">
                              <span
                                className={`px-2 py-0.5 rounded-full text-[10px] font-semibold font-mono ${
                                  t.confidence >= 0.9
                                    ? "bg-emerald-500/15 text-emerald-400 border border-emerald-500/25"
                                    : "bg-amber-500/15 text-amber-400 border border-amber-500/25"
                                }`}
                              >
                                {Math.round(t.confidence * 100)}%
                              </span>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                /* 2 & 3. ACCORDION / GROUPED VIEW (Doss Modern Expandable Cards) */
                <div className="space-y-3">
                  {groupedTransactions.map((grp) => {
                    const isExpanded = !!expandedGroups[grp.key];
                    const badge = getMerchantBadge(grp.title);
                    return (
                      <div
                        key={grp.key}
                        className="rounded-2xl bg-[#1c2438] border border-white/[0.10] overflow-hidden transition-all hover:border-white/[0.14]"
                      >
                        {/* Group Header Row */}
                        <div
                          onClick={() => toggleGroup(grp.key)}
                          className="px-5 py-3.5 flex items-center justify-between cursor-pointer hover:bg-white/[0.02] select-none"
                        >
                          <div className="flex items-center space-x-3.5">
                            <div
                              className={`w-8 h-8 rounded-xl flex items-center justify-center font-bold text-xs border ${badge.bg}`}
                            >
                              {badge.letter}
                            </div>
                            <div>
                              <div className="flex items-center space-x-2">
                                <span className="text-sm font-bold text-white font-sans">{grp.title}</span>
                                <span className="px-2 py-0.5 rounded-full text-[10px] bg-white/[0.06] text-zinc-300 font-mono">
                                  {grp.items.length} {grp.items.length === 1 ? "receipt" : "receipts"}
                                </span>
                              </div>
                              <span className="text-xs text-zinc-500 font-mono block mt-0.5">{grp.subtitle}</span>
                            </div>
                          </div>

                          <div className="flex items-center space-x-4">
                            <div className="text-right">
                              <div className="text-sm font-bold text-emerald-400 font-mono">
                                {grp.currency}{" "}
                                {grp.totalAmount.toLocaleString(undefined, {
                                  minimumFractionDigits: 2,
                                  maximumFractionDigits: 2,
                                })}
                              </div>
                              <span className="text-[10px] text-zinc-500 uppercase tracking-wider block">
                                Total Sum
                              </span>
                            </div>

                            <div className="w-7 h-7 rounded-lg bg-white/[0.04] text-zinc-400 flex items-center justify-center group-hover:text-white">
                              {isExpanded ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                            </div>
                          </div>
                        </div>

                        {/* Collapsible Content */}
                        {isExpanded && (
                          <div className="border-t border-white/[0.08] bg-[#182132]/60 p-4">
                            <table className="w-full text-left text-xs text-zinc-300">
                              <thead>
                                <tr className="text-zinc-500 uppercase text-[10px] tracking-wider border-b border-white/[0.06]">
                                  <th className="pb-2 px-3 font-semibold">Date</th>
                                  <th className="pb-2 px-3 font-semibold">Subject / Header</th>
                                  <th className="pb-2 px-3 font-semibold">Amount</th>
                                  <th className="pb-2 px-3 font-semibold">Category</th>
                                  <th className="pb-2 px-3 font-semibold">Reference ID</th>
                                </tr>
                              </thead>
                              <tbody className="divide-y divide-white/[0.04] font-mono text-[11px]">
                                {grp.items.map((item) => (
                                  <tr key={item.id} className="hover:bg-white/[0.02]">
                                    <td className="py-2.5 px-3 text-zinc-400">{item.date}</td>
                                    <td className="py-2.5 px-3 text-zinc-200 font-sans max-w-[260px] truncate">
                                      {item.subject || item.merchant_name}
                                    </td>
                                    <td className="py-2.5 px-3 text-emerald-400 font-bold">
                                      {item.currency}{" "}
                                      {item.amount.toLocaleString(undefined, { minimumFractionDigits: 2 })}
                                    </td>
                                    <td className="py-2.5 px-3 font-sans">
                                      <span className="px-2 py-0.5 rounded-full text-[10px] bg-blue-500/10 text-blue-300 border border-blue-500/20 font-medium">
                                        {item.category}
                                      </span>
                                    </td>
                                    <td className="py-2.5 px-3 text-zinc-400">{item.reference_id || "—"}</td>
                                  </tr>
                                ))}
                              </tbody>
                            </table>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </div>
              </>
            )}

            {activeView === "balances" && (
              <div className="space-y-6">
                {/* Grand Total & Reconciliation Summary */}
                <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Total Actual Balance
                    </span>
                    <div className="text-2xl font-bold text-white font-mono tracking-tight mt-2">
                      {bankBalances?.summary.currency || "INR"}{" "}
                      {(bankBalances?.summary.total_closing_balance ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      {bankBalances?.summary.account_count ?? 0} accounts
                      {bankBalances?.summary.as_of_date ? ` • As of ${bankBalances.summary.as_of_date}` : ""}
                    </div>
                  </div>

                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Total Closing Debits
                    </span>
                    <div className="text-2xl font-bold text-rose-300 font-mono tracking-tight mt-2">
                      {bankBalances?.summary.currency || "INR"}{" "}
                      {(bankBalances?.summary.total_debits ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                  </div>

                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Total Closing Credits
                    </span>
                    <div className="text-2xl font-bold text-emerald-300 font-mono tracking-tight mt-2">
                      {bankBalances?.summary.currency || "INR"}{" "}
                      {(bankBalances?.summary.total_credits ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                  </div>

                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Reconciliation
                    </span>
                    <div className="mt-2">
                      {bankBalances?.summary.all_reconciled !== false ? (
                        <span className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-xs font-semibold">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          <span>All Reconciled</span>
                        </span>
                      ) : (
                        <span className="inline-flex items-center space-x-1.5 px-2.5 py-1 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30 text-xs font-semibold">
                          <AlertTriangle className="w-3.5 h-3.5" />
                          <span>{bankBalances.summary.unreconciled_accounts.length} Mismatch</span>
                        </span>
                      )}
                    </div>
                    {bankBalances && bankBalances.summary.unreconciled_accounts.length > 0 && (
                      <div className="text-[11px] text-rose-300 mt-2">
                        Check{" "}
                        {bankBalances.summary.unreconciled_accounts
                          .map((u) => `${u.bank_name} ${u.account_number}`)
                          .join(", ")}
                      </div>
                    )}
                  </div>
                </div>

                {/* Dynamic Filter Bar for Balances */}
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-4 rounded-2xl bg-[#232d43] border border-white/[0.12]">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => setSelectedBankFilter("ALL")}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                        selectedBankFilter === "ALL"
                          ? "bg-blue-600 text-white"
                          : "bg-white/[0.05] text-zinc-300 hover:bg-white/[0.1]"
                      }`}
                    >
                      All Banks
                    </button>
                    {bankBalances &&
                      Object.keys(bankBalances.summary.per_bank_totals).map((bankName) => (
                        <button
                          key={bankName}
                          type="button"
                          onClick={() => setSelectedBankFilter(bankName)}
                          className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                            selectedBankFilter === bankName
                              ? "bg-blue-600 text-white"
                              : "bg-white/[0.05] text-zinc-300 hover:bg-white/[0.1]"
                          }`}
                        >
                          {bankName}
                        </button>
                      ))}
                    <button
                      type="button"
                      onClick={() => setOnlyMismatches(!onlyMismatches)}
                      className={`px-3 py-1.5 rounded-lg text-xs font-semibold border cursor-pointer ${
                        onlyMismatches
                          ? "bg-rose-500/20 text-rose-200 border-rose-500/40"
                          : "bg-white/[0.03] text-zinc-400 border-white/[0.08] hover:text-zinc-200"
                      }`}
                    >
                      Mismatches Only
                    </button>
                  </div>

                  <div className="relative w-full md:w-64">
                    <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={balanceSearch}
                      onChange={(e) => setBalanceSearch(e.target.value)}
                      placeholder="Search bank, account, file..."
                      className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-[#182032] border border-white/[0.1] text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-blue-500"
                    />
                  </div>
                </div>

                {/* Account History Drawer (Dynamic on click) */}
                {selectedAccountHistory && (
                  <div className="rounded-2xl bg-[#1c2438] border border-blue-500/30 p-5 space-y-3">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center space-x-2">
                        <History className="w-4 h-4 text-blue-400" />
                        <h3 className="text-sm font-bold text-white">
                          History: {selectedAccountHistory.bank_name} ({selectedAccountHistory.account})
                        </h3>
                      </div>
                      <button
                        type="button"
                        onClick={() => setSelectedAccountHistory(null)}
                        className="p-1 rounded-lg hover:bg-white/[0.08] text-zinc-400 hover:text-white cursor-pointer"
                      >
                        <X className="w-4 h-4" />
                      </button>
                    </div>
                    {selectedAccountHistory.loading ? (
                      <div className="text-xs text-zinc-400 py-2">Loading account history...</div>
                    ) : selectedAccountHistory.items.length === 0 ? (
                      <div className="text-xs text-zinc-400 py-2">No historical snapshots found.</div>
                    ) : (
                      <div className="overflow-x-auto">
                        <table className="w-full text-left text-xs">
                          <thead>
                            <tr className="text-zinc-400 uppercase text-[10px] tracking-wider border-b border-white/[0.08]">
                              <th className="py-2 px-3">As Of</th>
                              <th className="py-2 px-3 text-right">Opening</th>
                              <th className="py-2 px-3 text-right">Debits</th>
                              <th className="py-2 px-3 text-right">Credits</th>
                              <th className="py-2 px-3 text-right">Closing</th>
                              <th className="py-2 px-3">Status</th>
                              <th className="py-2 px-3">Source</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-white/[0.05]">
                            {selectedAccountHistory.items.map((h) => (
                              <tr key={h.id}>
                                <td className="py-2 px-3 font-mono text-zinc-300">{h.as_of_date || "—"}</td>
                                <td className="py-2 px-3 text-right font-mono text-zinc-300">
                                  {h.opening_balance != null ? h.opening_balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                                </td>
                                <td className="py-2 px-3 text-right font-mono text-rose-300">
                                  {h.total_debits != null ? h.total_debits.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                                </td>
                                <td className="py-2 px-3 text-right font-mono text-emerald-300">
                                  {h.total_credits != null ? h.total_credits.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "—"}
                                </td>
                                <td className="py-2 px-3 text-right font-mono font-bold text-white">
                                  {h.currency} {h.closing_balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                                </td>
                                <td className="py-2 px-3 text-[10px]">
                                  {h.mismatch ? (
                                    <span className="text-rose-300 font-semibold">Mismatch</span>
                                  ) : h.is_reconciled ? (
                                    <span className="text-emerald-300 font-semibold">Reconciled</span>
                                  ) : (
                                    <span className="text-zinc-400">Reported</span>
                                  )}
                                </td>
                                <td className="py-2 px-3 text-zinc-400">{h.source_file || "Email body"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </div>
                )}

                {/* Per-Bank Cards */}
                {!bankBalances || filteredBalances.length === 0 ? (
                  <div className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-12 text-center text-zinc-400 text-sm">
                    {bankBalances && bankBalances.items.length > 0
                      ? "No accounts match the current filter."
                      : "No bank balance snapshots found yet. Sync your mailbox or parse queued emails."}
                  </div>
                ) : (
                  Object.values(bankBalances.summary.per_bank_totals)
                    .filter((bs) => filteredBalances.some((b) => b.bank_name === bs.bank_name))
                    .map((bankSummary) => {
                      const bankAccounts = filteredBalances.filter(
                        (b) => b.bank_name === bankSummary.bank_name
                      );
                      return (
                      <div
                        key={bankSummary.bank_name}
                        className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 shadow-[0_12px_40px_rgba(0,0,0,0.3)]"
                      >
                        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 pb-3 border-b border-white/[0.08]">
                          <div className="flex items-center space-x-3">
                            <Landmark className="w-4 h-4 text-blue-400" />
                            <h3 className="text-base font-bold text-white">{bankSummary.bank_name}</h3>
                            <span className="text-xs px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300 font-mono">
                              {bankSummary.account_count} {bankSummary.account_count === 1 ? "account" : "accounts"}
                            </span>
                            {bankSummary.all_reconciled ? (
                              <span className="px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[11px] font-semibold">
                                Reconciled
                              </span>
                            ) : (
                              <span className="px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30 text-[11px] font-semibold">
                                Mismatch
                              </span>
                            )}
                          </div>
                          <div className="text-right">
                            <div className="text-[10px] uppercase tracking-wider text-zinc-400">
                              Bank Total Closing
                            </div>
                            <div className="text-lg font-bold text-white font-mono">
                              {bankSummary.currency}{" "}
                              {bankSummary.total_closing_balance.toLocaleString(undefined, {
                                minimumFractionDigits: 2,
                                maximumFractionDigits: 2,
                              })}
                            </div>
                          </div>
                        </div>

                        <div className="overflow-x-auto">
                          <table className="w-full text-left text-xs">
                            <thead>
                              <tr className="text-zinc-400 uppercase text-[10px] tracking-wider border-b border-white/[0.08]">
                                <th className="py-2 px-3">Account</th>
                                <th className="py-2 px-3">Type</th>
                                <th className="py-2 px-3 text-right">Opening</th>
                                <th className="py-2 px-3 text-right">Debits</th>
                                <th className="py-2 px-3 text-right">Credits</th>
                                <th className="py-2 px-3 text-right">Closing Balance</th>
                                <th className="py-2 px-3">Status</th>
                                <th className="py-2 px-3">As Of</th>
                                <th className="py-2 px-3">Source File</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-white/[0.05]">
                              {bankAccounts.map((acct) => (
                                <tr
                                  key={acct.id}
                                  onClick={() => fetchAccountHistory(acct.account_number, acct.bank_name)}
                                  className="hover:bg-white/[0.04] cursor-pointer"
                                  title="Click to view account history"
                                >
                                  <td className="py-3 px-3 font-mono text-zinc-200">{acct.account_number}</td>
                                  <td className="py-3 px-3 text-zinc-400">{acct.account_type || "—"}</td>
                                  <td className="py-3 px-3 text-right font-mono text-zinc-300">
                                    {acct.opening_balance != null
                                      ? acct.opening_balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                                      : "—"}
                                  </td>
                                  <td className="py-3 px-3 text-right font-mono text-rose-300">
                                    {acct.total_debits != null
                                      ? acct.total_debits.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                                      : "—"}
                                  </td>
                                  <td className="py-3 px-3 text-right font-mono text-emerald-300">
                                    {acct.total_credits != null
                                      ? acct.total_credits.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                                      : "—"}
                                  </td>
                                  <td className="py-3 px-3 text-right font-mono font-bold text-white">
                                    {acct.currency}{" "}
                                    {acct.closing_balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                                  </td>
                                  <td className="py-3 px-3">
                                    {acct.mismatch ? (
                                      <div className="inline-flex flex-col">
                                        <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30 text-[10px] font-semibold">
                                          <AlertTriangle className="w-3 h-3" />
                                          <span>Mismatch</span>
                                        </span>
                                        {acct.calculated_closing_balance != null && (
                                          <span className="text-[10px] text-rose-300/80 font-mono mt-0.5">
                                            Calc: {acct.calculated_closing_balance.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                                          </span>
                                        )}
                                      </div>
                                    ) : acct.is_reconciled ? (
                                      <span className="inline-flex items-center space-x-1 px-2 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30 text-[10px] font-semibold">
                                        <CheckCircle2 className="w-3 h-3" />
                                        <span>Reconciled</span>
                                      </span>
                                    ) : (
                                      <span className="text-zinc-500 text-[10px]">Reported</span>
                                    )}
                                  </td>
                                  <td className="py-3 px-3 font-mono text-zinc-400">{acct.as_of_date || "—"}</td>
                                  <td className="py-3 px-3 text-zinc-400 truncate max-w-[180px]" title={acct.source_file || ""}>
                                    {acct.source_file || "Email body"}
                                  </td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      </div>
                    );
                  })
                )}
              </div>
            )}

            {activeView === "mutual_funds" && (
              <div className="space-y-6">
                {/* 3 Summary Cards: Liquid, Other, Total */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Liquid Assets
                    </span>
                    <div className="text-2xl font-bold text-emerald-300 font-mono tracking-tight mt-2">
                      {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.liquid_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      Liquid / Overnight / Money Market
                    </div>
                  </div>

                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Other Mutual Funds
                    </span>
                    <div className="text-2xl font-bold text-indigo-300 font-mono tracking-tight mt-2">
                      {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.other_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      Equity / Debt / Hybrid / Other
                    </div>
                  </div>

                  <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
                    <span className="text-zinc-400 uppercase tracking-wider text-[10px] font-semibold">
                      Total Portfolio Value
                    </span>
                    <div className="text-2xl font-bold text-white font-mono tracking-tight mt-2">
                      {mutualFunds?.summary.currency || "INR"}{" "}
                      {(mutualFunds?.summary.total_value ?? 0).toLocaleString(undefined, {
                        minimumFractionDigits: 2,
                        maximumFractionDigits: 2,
                      })}
                    </div>
                    <div className="text-[11px] text-zinc-400 mt-1">
                      {mutualFunds?.summary.holding_count ?? 0} holdings
                      {mutualFunds?.summary.as_of_date ? ` • As of ${mutualFunds.summary.as_of_date}` : ""}
                    </div>
                  </div>
                </div>

                {/* Dynamic Filter Bar for Mutual Funds */}
                <div className="flex flex-col md:flex-row md:items-center justify-between gap-3 p-4 rounded-2xl bg-[#232d43] border border-white/[0.12]">
                  <div className="flex flex-wrap items-center gap-2">
                    {["ALL", "Liquid", "Equity", "Debt", "Hybrid", "Other"].map((cat) => (
                      <button
                        key={cat}
                        type="button"
                        onClick={() => setSelectedMfCategory(cat)}
                        className={`px-3 py-1.5 rounded-lg text-xs font-semibold cursor-pointer ${
                          selectedMfCategory === cat
                            ? "bg-blue-600 text-white"
                            : "bg-white/[0.05] text-zinc-300 hover:bg-white/[0.1]"
                        }`}
                      >
                        {cat === "ALL" ? "All Categories" : cat}
                      </button>
                    ))}
                  </div>
                  <div className="relative w-full md:w-64">
                    <Search className="w-3.5 h-3.5 text-zinc-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={mfSearch}
                      onChange={(e) => setMfSearch(e.target.value)}
                      placeholder="Search scheme, AMC, folio..."
                      className="w-full pl-8 pr-3 py-1.5 rounded-lg bg-[#182032] border border-white/[0.1] text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-blue-500"
                    />
                  </div>
                </div>

                {/* Holdings Table */}
                <div className="rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 shadow-[0_12px_40px_rgba(0,0,0,0.3)]">
                  <div className="flex items-center justify-between mb-4">
                    <div className="flex items-center space-x-2.5">
                      <TrendingUp className="w-4 h-4 text-blue-400" />
                      <h3 className="text-base font-bold text-white">Holdings</h3>
                      <span className="text-xs px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-300 font-mono">
                        {filteredMutualFunds.length}
                      </span>
                    </div>
                    <div className="text-xs font-mono text-zinc-300">
                      Filtered Total:{" "}
                      <span className="font-bold text-white">
                        {mutualFunds?.summary.currency || "INR"}{" "}
                        {filteredMutualFunds
                          .reduce((acc, h) => acc + (h.current_value || 0), 0)
                          .toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                      </span>
                    </div>
                  </div>

                  {!mutualFunds || filteredMutualFunds.length === 0 ? (
                    <div className="py-10 text-center text-zinc-400 text-sm">
                      {mutualFunds && mutualFunds.items.length > 0
                        ? "No mutual fund holdings match the current filter."
                        : "No mutual fund holdings found yet. Sync your mailbox or parse queued emails."}
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead>
                          <tr className="text-zinc-400 uppercase text-[10px] tracking-wider border-b border-white/[0.08]">
                            <th className="py-2 px-3">Scheme Name</th>
                            <th className="py-2 px-3">AMC</th>
                            <th className="py-2 px-3">Folio</th>
                            <th className="py-2 px-3">Category</th>
                            <th className="py-2 px-3 text-right">Units</th>
                            <th className="py-2 px-3 text-right">NAV</th>
                            <th className="py-2 px-3 text-right">Invested</th>
                            <th className="py-2 px-3 text-right">Current Value</th>
                            <th className="py-2 px-3">As Of</th>
                            <th className="py-2 px-3">Source File</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-white/[0.05]">
                          {filteredMutualFunds.map((h) => (
                            <tr key={h.id} className="hover:bg-white/[0.02]">
                              <td className="py-3 px-3 font-semibold text-white">{h.fund_name}</td>
                              <td className="py-3 px-3 text-zinc-400">{h.amc_name || "—"}</td>
                              <td className="py-3 px-3 font-mono text-zinc-300">{h.folio_number || "—"}</td>
                              <td className="py-3 px-3">
                                <span
                                  className={`px-2 py-0.5 rounded-full text-[10px] font-semibold border ${
                                    h.category === "Liquid"
                                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                                      : "bg-indigo-500/15 text-indigo-300 border-indigo-500/30"
                                  }`}
                                >
                                  {h.category}
                                </span>
                              </td>
                              <td className="py-3 px-3 text-right font-mono text-zinc-300">
                                {h.units != null ? h.units.toLocaleString(undefined, { maximumFractionDigits: 4 }) : "—"}
                              </td>
                              <td className="py-3 px-3 text-right font-mono text-zinc-300">
                                {h.nav != null ? h.nav.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 4 }) : "—"}
                              </td>
                              <td className="py-3 px-3 text-right font-mono text-zinc-400">
                                {h.invested_value != null
                                  ? h.invested_value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
                                  : "—"}
                              </td>
                              <td className="py-3 px-3 text-right font-mono font-bold text-white">
                                {h.currency}{" "}
                                {h.current_value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                              </td>
                              <td className="py-3 px-3 font-mono text-zinc-400">{h.as_of_date || "—"}</td>
                              <td className="py-3 px-3 text-zinc-400 truncate max-w-[180px]" title={h.source_file || ""}>
                                {h.source_file || "Email body"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Candidate Queue Toggle Drawer */}
            <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] overflow-hidden">
              <button
                type="button"
                onClick={() => setShowCandidateQueue(!showCandidateQueue)}
                className="w-full px-5 py-3.5 flex items-center justify-between text-xs text-zinc-400 hover:text-white transition"
              >
                <div className="flex items-center space-x-2.5">
                  <Layers className="w-4 h-4 text-blue-400" />
                  <span className="font-semibold text-zinc-200">Candidate Queue</span>
                  <span className="px-2 py-0.5 rounded-full bg-white/[0.06] text-zinc-400 text-[10px] font-mono">
                    {candidates.length} shown
                  </span>
                </div>
                {showCandidateQueue ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
              </button>

              {showCandidateQueue && (
                <div className="border-t border-white/[0.06] p-5 overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead>
                      <tr className="text-zinc-500 uppercase text-[10px] tracking-wider border-b border-white/[0.06]">
                        <th className="pb-2 px-3 font-semibold">Message ID</th>
                        <th className="pb-2 px-3 font-semibold">Thread ID</th>
                        <th className="pb-2 px-3 font-semibold">Status</th>
                        <th className="pb-2 px-3 font-semibold">Discovered At</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-white/[0.04] font-mono text-[11px]">
                      {candidates.map((msg) => (
                        <tr key={msg.message_id} className="hover:bg-white/[0.02]">
                          <td className="py-2 px-3 text-indigo-300">{msg.message_id}</td>
                          <td className="py-2 px-3 text-zinc-500">{msg.thread_id || "—"}</td>
                          <td className="py-2 px-3">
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
                          <td className="py-2 px-3 text-zinc-500 font-sans">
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
          </div>
        ) : (
          /* Disconnected State (Hero Onboarding inspired by Doss Landing Page) */
          <div className="space-y-8 py-4">
            {/* Minimal Hero Section */}
            <div className="text-center max-w-xl mx-auto space-y-2">
              <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white font-sans">
                Connect Mailbox
              </h1>
              <p className="text-xs sm:text-sm text-zinc-400">
                Sync receipts and subscriptions locally into encrypted storage.
              </p>
            </div>

            {/* Connection Card (Doss Clean Glass Modal Style) */}
            <div className="max-w-md mx-auto rounded-3xl bg-[#232d43] border border-white/[0.12] p-6 sm:p-7 shadow-[0_16px_50px_rgba(0,0,0,0.5)] backdrop-blur-2xl relative overflow-hidden">
              {/* Tab Selector */}
              <div className="flex items-center justify-center p-1 rounded-2xl bg-white/[0.03] border border-white/[0.08] mb-5">
                <button
                  type="button"
                  onClick={() => setActiveLoginTab("imap")}
                  className={`flex-1 py-1.5 rounded-xl text-xs font-semibold transition cursor-pointer ${
                    activeLoginTab === "imap"
                      ? "bg-white text-zinc-950 shadow-sm"
                      : "text-zinc-400 hover:text-white"
                  }`}
                >
                  App Password
                </button>
                <button
                  type="button"
                  onClick={() => setActiveLoginTab("oauth")}
                  className={`flex-1 py-1.5 rounded-xl text-xs font-semibold transition cursor-pointer ${
                    activeLoginTab === "oauth"
                      ? "bg-white text-zinc-950 shadow-sm"
                      : "text-zinc-400 hover:text-white"
                  }`}
                >
                  Google OAuth
                </button>
              </div>

              {/* TAB 1: OPTION A - UNIFIED SECURE IMAP */}
              {activeLoginTab === "imap" && (
                <form onSubmit={handleSaveImap} className="space-y-4">
                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-zinc-400 mb-2 tracking-wider">
                      Select Email Provider
                    </label>
                    <div className="grid grid-cols-4 gap-2">
                      <button
                        type="button"
                        onClick={() => setImapProvider("gmail")}
                        className={`py-2 px-2.5 rounded-xl border text-xs font-medium flex items-center justify-center space-x-1.5 transition cursor-pointer ${
                          imapProvider === "gmail"
                            ? "bg-red-500/10 border-red-500/30 text-white shadow-sm"
                            : "bg-white/[0.02] border-white/[0.06] text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        <span className="w-2 h-2 rounded-full bg-red-400" />
                        <span>Gmail</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setImapProvider("outlook")}
                        className={`py-2 px-2.5 rounded-xl border text-xs font-medium flex items-center justify-center space-x-1.5 transition cursor-pointer ${
                          imapProvider === "outlook"
                            ? "bg-blue-500/10 border-blue-500/30 text-white shadow-sm"
                            : "bg-white/[0.02] border-white/[0.06] text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        <span className="w-2 h-2 rounded-full bg-blue-400" />
                        <span>Outlook</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setImapProvider("yahoo")}
                        className={`py-2 px-2.5 rounded-xl border text-xs font-medium flex items-center justify-center space-x-1.5 transition cursor-pointer ${
                          imapProvider === "yahoo"
                            ? "bg-purple-500/10 border-purple-500/30 text-white shadow-sm"
                            : "bg-white/[0.02] border-white/[0.06] text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        <span className="w-2 h-2 rounded-full bg-purple-400" />
                        <span>Yahoo</span>
                      </button>

                      <button
                        type="button"
                        onClick={() => setImapProvider("custom")}
                        className={`py-2 px-2.5 rounded-xl border text-xs font-medium flex items-center justify-center space-x-1.5 transition cursor-pointer ${
                          imapProvider === "custom"
                            ? "bg-emerald-500/10 border-emerald-500/30 text-white shadow-sm"
                            : "bg-white/[0.02] border-white/[0.06] text-zinc-400 hover:text-zinc-200"
                        }`}
                      >
                        <span className="w-2 h-2 rounded-full bg-emerald-400" />
                        <span>Custom</span>
                      </button>
                    </div>
                  </div>

                  {imapProvider === "custom" && (
                    <div className="grid grid-cols-3 gap-2.5">
                      <div className="col-span-2">
                        <label className="block text-[11px] font-semibold uppercase text-zinc-400 mb-1 tracking-wider">
                          Host
                        </label>
                        <input
                          type="text"
                          required
                          value={imapServer}
                          onChange={(e) => setImapServer(e.target.value)}
                          placeholder="imap.domain.com"
                          className="w-full text-xs px-3 py-2 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500 font-mono transition"
                        />
                      </div>
                      <div>
                        <label className="block text-[11px] font-semibold uppercase text-zinc-400 mb-1 tracking-wider">
                          Port
                        </label>
                        <input
                          type="number"
                          value={imapPort}
                          onChange={(e) => setImapPort(Number(e.target.value) || 993)}
                          placeholder="993"
                          className="w-full text-xs px-3 py-2 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500 font-mono transition"
                        />
                      </div>
                    </div>
                  )}

                  {/* App Password helper quicklinks */}
                  <div className="text-[11px] text-zinc-400 flex items-center justify-between">
                    <span>App Passcode:</span>
                    <div className="flex items-center space-x-2">
                      {imapProvider === "gmail" && (
                        <a
                          href="https://myaccount.google.com/apppasswords"
                          target="_blank"
                          rel="noreferrer"
                          className="text-blue-400 hover:underline inline-flex items-center space-x-0.5"
                        >
                          <span>Google Security</span>
                          <ArrowUpRight className="w-3 h-3" />
                        </a>
                      )}
                      {imapProvider === "outlook" && (
                        <a
                          href="https://account.live.com/proofs/manage/additional"
                          target="_blank"
                          rel="noreferrer"
                          className="text-blue-400 hover:underline inline-flex items-center space-x-0.5"
                        >
                          <span>Microsoft Security</span>
                          <ArrowUpRight className="w-3 h-3" />
                        </a>
                      )}
                      {imapProvider === "yahoo" && (
                        <a
                          href="https://login.yahoo.com/account/security"
                          target="_blank"
                          rel="noreferrer"
                          className="text-blue-400 hover:underline inline-flex items-center space-x-0.5"
                        >
                          <span>Yahoo Security</span>
                          <ArrowUpRight className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-zinc-400 mb-1 tracking-wider">
                      Email
                    </label>
                    <input
                      type="email"
                      required
                      value={imapEmail}
                      onChange={(e) => setImapEmail(e.target.value)}
                      placeholder="e.g. you@gmail.com"
                      className="w-full text-xs px-3.5 py-2.5 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500 font-mono transition"
                    />
                  </div>

                  <div>
                    <label className="block text-[11px] font-semibold uppercase text-zinc-400 mb-1 tracking-wider">
                      16-Character App Password
                    </label>
                    <input
                      type="password"
                      required
                      value={imapPassword}
                      onChange={(e) => setImapPassword(e.target.value)}
                      placeholder="xxxx xxxx xxxx xxxx"
                      className="w-full text-xs px-3.5 py-2.5 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-100 placeholder-zinc-600 focus:outline-none focus:border-blue-500 font-mono transition"
                    />
                    <span className="text-[10px] text-zinc-500 mt-1 block">
                      Read-only IMAP • Encrypted in OS Keychain
                    </span>
                  </div>

                  {imapMsg && (
                    <div
                      className={`text-xs p-3 rounded-xl border flex items-center space-x-2 ${
                        imapMsg.type === "success"
                          ? "bg-emerald-500/10 border-emerald-500/20 text-emerald-400"
                          : "bg-red-500/10 border-red-500/20 text-red-400"
                      }`}
                    >
                      {imapMsg.type === "success" ? (
                        <CheckCircle2 className="w-4 h-4 flex-shrink-0" />
                      ) : (
                        <AlertCircle className="w-4 h-4 flex-shrink-0" />
                      )}
                      <span>{imapMsg.text}</span>
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={imapSaving}
                    className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs transition shadow-sm flex items-center justify-center space-x-2 cursor-pointer disabled:opacity-50"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    <span>{imapSaving ? "Connecting..." : "Connect"}</span>
                  </button>
                </form>
              )}

              {/* TAB 2: OPTION B - GOOGLE CLOUD OAUTH */}
              {activeLoginTab === "oauth" && (
                <div className="space-y-4">
                  <p className="text-xs text-zinc-400">
                    Loopback OAuth with <code className="text-xs px-1.5 py-0.5 rounded bg-white/[0.04] text-blue-400">gmail.readonly</code> scope.
                  </p>

                  {authStatus.error_message && (
                    <div className="bg-red-500/10 border border-red-500/20 rounded-xl p-3 text-xs text-red-400 flex items-start space-x-2">
                      <AlertCircle className="w-4 h-4 flex-shrink-0 mt-0.5" />
                      <span>{authStatus.error_message}</span>
                    </div>
                  )}

                  {authStatus.status === "in_progress" ? (
                    <div className="rounded-2xl bg-blue-950/20 border border-blue-500/30 p-5 text-center space-y-3">
                      <RefreshCw className="w-6 h-6 text-blue-400 mx-auto" />
                      <h4 className="text-sm font-semibold text-white">Awaiting Google Consent</h4>
                      <p className="text-xs text-zinc-400">
                        Grant read-only access in your browser.
                      </p>
                      {authStatus.auth_url && (
                        <a
                          href={authStatus.auth_url}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-flex items-center space-x-1 text-xs text-blue-400 hover:underline font-medium"
                        >
                          <span>Open URL manually</span>
                          <ArrowUpRight className="w-3 h-3" />
                        </a>
                      )}
                    </div>
                  ) : (
                    <button
                      onClick={handleStartAuth}
                      disabled={isStartingAuth}
                      className="w-full py-2.5 rounded-xl bg-blue-600 hover:bg-blue-500 text-white font-semibold text-xs transition shadow-sm flex items-center justify-center space-x-2 cursor-pointer disabled:opacity-50"
                    >
                      <Mail className="w-3.5 h-3.5" />
                      <span>Sign in with Google</span>
                    </button>
                  )}

                  {/* Credentials Collapsible */}
                  <div className="pt-3 border-t border-white/[0.06]">
                    <button
                      type="button"
                      onClick={() => setShowCredForm(!showCredForm)}
                      className="w-full flex items-center justify-between text-xs text-zinc-400 hover:text-white"
                    >
                      <span className="flex items-center space-x-1.5">
                        <KeyRound className="w-3.5 h-3.5" />
                        <span>
                          {credentials.configured
                            ? `Client ID (${credentials.client_id_preview || "configured"})`
                            : "Configure Client ID & Secret"}
                        </span>
                      </span>
                      {showCredForm ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
                    </button>

                    {showCredForm && (
                      <form onSubmit={handleSaveCredentials} className="mt-3 space-y-2.5">
                        <input
                          type="text"
                          value={clientIdInput}
                          onChange={(e) => setClientIdInput(e.target.value)}
                          placeholder="Client ID (123...apps.googleusercontent.com)"
                          className="w-full text-xs px-3 py-2 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-200 font-mono"
                        />
                        <input
                          type="password"
                          value={clientSecretInput}
                          onChange={(e) => setClientSecretInput(e.target.value)}
                          placeholder="Client Secret (GOCSPX-...)"
                          className="w-full text-xs px-3 py-2 rounded-xl bg-[#182132] border border-white/[0.12] text-zinc-200 font-mono"
                        />
                        {credMsg && (
                          <p
                            className={`text-[11px] ${
                              credMsg.type === "success" ? "text-emerald-400" : "text-red-400"
                            }`}
                          >
                            {credMsg.text}
                          </p>
                        )}
                        <button
                          type="submit"
                          disabled={credSaving}
                          className="px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-white/[0.1] hover:bg-white/[0.15] text-white"
                        >
                          {credSaving ? "Saving..." : "Save to Keychain"}
                        </button>
                      </form>
                    )}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Architectural Principles (3 Footnote Cards) */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 pt-2">
          <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
            <div className="w-7 h-7 rounded-lg bg-blue-500/10 text-blue-400 flex items-center justify-center mb-2.5 border border-blue-500/20">
              <Server className="w-3.5 h-3.5" />
            </div>
            <h3 className="text-xs font-bold text-white uppercase tracking-wider mb-1">
              In-Memory Parsing
            </h3>
            <p className="text-xs text-zinc-400">
              Decoded in RAM; email bodies deleted immediately after parsing.
            </p>
          </div>

          <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
            <div className="w-7 h-7 rounded-lg bg-indigo-500/10 text-indigo-400 flex items-center justify-center mb-2.5 border border-indigo-500/20">
              <Database className="w-3.5 h-3.5" />
            </div>
            <h3 className="text-xs font-bold text-white uppercase tracking-wider mb-1">
              SQLCipher Encrypted
            </h3>
            <p className="text-xs text-zinc-400">
              AES-256 local database with key secured in OS Keychain.
            </p>
          </div>

          <div className="rounded-2xl bg-[#232d43] border border-white/[0.12] p-5">
            <div className="w-7 h-7 rounded-lg bg-purple-500/10 text-purple-400 flex items-center justify-center mb-2.5 border border-purple-500/20">
              <ShieldCheck className="w-3.5 h-3.5" />
            </div>
            <h3 className="text-xs font-bold text-white uppercase tracking-wider mb-1">
              100% Localhost
            </h3>
            <p className="text-xs text-zinc-400">
              Binds to 127.0.0.1. Zero external telemetry or third-party servers.
            </p>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-white/[0.06] py-5 text-center text-xs text-zinc-500">
        <p>EmailAgent &bull; Local-First Personal Finance</p>
      </footer>
    </div>
  );
}
