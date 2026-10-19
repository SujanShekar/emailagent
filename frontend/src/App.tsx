import React, { useEffect, useState, useRef } from "react";
import {
  ShieldCheck,
  Lock,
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

  const [isStartingAuth, setIsStartingAuth] = useState(false);
  const [isDisconnecting, setIsDisconnecting] = useState(false);

  const pollIntervalRef = useRef<number | null>(null);

  const fetchStatus = async () => {
    try {
      const res = await fetch("/api/auth/google/status");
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
      const res = await fetch("/api/auth/credentials");
      if (res.ok) {
        const data: CredentialsInfo = await res.json();
        setCredentials(data);
      }
    } catch (err) {
      console.error("Failed to fetch credentials info", err);
    }
  };

  useEffect(() => {
    fetchStatus();
    fetchCredentials();
  }, []);

  // Poll status when auth is in progress
  useEffect(() => {
    if (authStatus.status === "in_progress") {
      pollIntervalRef.current = window.setInterval(async () => {
        await fetchStatus();
      }, 1500);
    } else {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
        pollIntervalRef.current = null;
      }
    }

    return () => {
      if (pollIntervalRef.current) {
        clearInterval(pollIntervalRef.current);
      }
    };
  }, [authStatus.status]);

  const handleStartAuth = async () => {
    setIsStartingAuth(true);
    setCredMsg(null);
    try {
      const res = await fetch("/api/auth/google/start", {
        method: "POST",
      });
      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || "Failed to start Google OAuth flow");
      }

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
      const res = await fetch("/api/auth/google/disconnect", {
        method: "POST",
      });
      if (res.ok) {
        await fetchStatus();
      }
    } catch (err) {
      console.error("Failed to disconnect", err);
    } finally {
      setIsDisconnecting(false);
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
      const res = await fetch("/api/auth/credentials", {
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
                Local-First
              </span>
            </div>
          </div>

          <div className="flex items-center space-x-4 text-xs">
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

      {/* Main Content Area */}
      <main className="flex-1 max-w-4xl w-full mx-auto px-6 py-12 flex flex-col justify-center">
        {/* Hero Tagline */}
        <div className="text-center mb-10">
          <h1 className="text-3xl sm:text-4xl font-extrabold tracking-tight text-white mb-3">
            Local-First Payment Email Dashboard
          </h1>
          <p className="text-gray-400 max-w-xl mx-auto text-sm sm:text-base leading-relaxed">
            Parse payment confirmations, receipts, and subscriptions right on your own machine.
            Zero cloud servers. Encrypted local storage.
          </p>
        </div>

        {/* Primary Connection Card */}
        <div className="bg-[#111827] border border-gray-800 rounded-2xl p-8 shadow-2xl shadow-black/50 relative overflow-hidden">
          {/* Subtle Accent Glow */}
          <div className="absolute -top-24 -right-24 w-64 h-64 bg-purple-600/10 rounded-full blur-3xl pointer-events-none" />

          {/* Connected State */}
          {authStatus.authenticated ? (
            <div className="space-y-6">
              <div className="flex items-start justify-between">
                <div className="flex items-center space-x-4">
                  <div className="w-12 h-12 rounded-2xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center">
                    <CheckCircle2 className="w-6 h-6 text-emerald-400" />
                  </div>
                  <div>
                    <div className="flex items-center space-x-2">
                      <h2 className="text-xl font-bold text-white">Gmail Connected</h2>
                      <span className="inline-flex items-center px-2 py-0.5 rounded-full text-xs font-medium bg-emerald-500/10 text-emerald-400 border border-emerald-500/20">
                        Active
                      </span>
                    </div>
                    <p className="text-sm text-gray-400 mt-0.5">
                      {authStatus.email ? (
                        <span>Authenticated as <strong className="text-gray-200">{authStatus.email}</strong></span>
                      ) : (
                        "OAuth 2.0 PKCE Authorization Established"
                      )}
                    </p>
                  </div>
                </div>

                <button
                  onClick={handleDisconnect}
                  disabled={isDisconnecting}
                  className="px-4 py-2 rounded-xl bg-gray-800/80 hover:bg-red-950/40 hover:text-red-400 text-gray-300 border border-gray-700/60 hover:border-red-500/30 text-sm font-medium transition flex items-center space-x-2"
                >
                  {isDisconnecting ? (
                    <RefreshCw className="w-4 h-4 animate-spin" />
                  ) : (
                    <LogOut className="w-4 h-4" />
                  )}
                  <span>Disconnect</span>
                </button>
              </div>

              {/* Security & Sync Details Card */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-4 border-t border-gray-800/80 text-xs">
                <div className="bg-[#0b0f19] border border-gray-800/80 rounded-xl p-3.5">
                  <span className="text-gray-500 block mb-1 uppercase tracking-wider font-semibold">Scope Granted</span>
                  <span className="text-emerald-400 font-mono text-[11px] block truncate">
                    gmail.readonly
                  </span>
                  <span className="text-gray-500 mt-1 block">Read-only (no send or delete)</span>
                </div>

                <div className="bg-[#0b0f19] border border-gray-800/80 rounded-xl p-3.5">
                  <span className="text-gray-500 block mb-1 uppercase tracking-wider font-semibold">Token Storage</span>
                  <span className="text-purple-400 font-semibold flex items-center space-x-1">
                    <ShieldCheck className="w-3.5 h-3.5" />
                    <span>OS Keychain</span>
                  </span>
                  <span className="text-gray-500 mt-1 block">Encrypted in OS Credential Locker</span>
                </div>

                <div className="bg-[#0b0f19] border border-gray-800/80 rounded-xl p-3.5">
                  <span className="text-gray-500 block mb-1 uppercase tracking-wider font-semibold">Loopback Port</span>
                  <span className="text-gray-300 font-mono">127.0.0.1 (Dynamic)</span>
                  <span className="text-gray-500 mt-1 block">Loopback redirect with PKCE</span>
                </div>
              </div>

              <div className="bg-emerald-950/20 border border-emerald-500/20 rounded-xl p-4 flex items-center space-x-3 text-sm text-emerald-300">
                <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0" />
                <span>
                  Phase 1 complete! The backend holds the secure refresh token in your OS Keychain. Ready for Phase 2 (Gmail backfill & incremental sync).
                </span>
              </div>
            </div>
          ) : (
            /* Disconnected State */
            <div className="space-y-6">
              <div className="flex items-start space-x-4">
                <div className="w-12 h-12 rounded-2xl bg-purple-500/10 border border-purple-500/20 flex items-center justify-center flex-shrink-0">
                  <KeyRound className="w-6 h-6 text-purple-400" />
                </div>
                <div>
                  <h2 className="text-xl font-bold text-white">Connect your Gmail Account</h2>
                  <p className="text-sm text-gray-400 mt-1 leading-relaxed">
                    Authenticate securely using Google's installed app flow with PKCE. We request strictly{" "}
                    <code className="text-xs bg-gray-900 px-1.5 py-0.5 rounded text-purple-300 border border-gray-800">
                      gmail.readonly
                    </code>{" "}
                    to scan payment emails. Your credentials stay exclusively on this computer.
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
          )}
        </div>

        {/* Architectural Principles Cards */}
        <div className="grid grid-cols-1 md:grid-cols-3 gap-5 mt-10">
          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-purple-500/10 flex items-center justify-center mb-3">
              <Server className="w-4 h-4 text-purple-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">100% Localhost Only</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              API binds strictly to 127.0.0.1. No external cloud servers or tracking. The only outbound connection is to Google.
            </p>
          </div>

          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/10 flex items-center justify-center mb-3">
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">Read-Only Scope</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              Uses the least-privilege <code className="text-purple-300">gmail.readonly</code> scope. The app cannot send, modify, or delete any emails.
            </p>
          </div>

          <div className="bg-[#111827]/70 border border-gray-800/80 rounded-xl p-5">
            <div className="w-8 h-8 rounded-lg bg-indigo-500/10 flex items-center justify-center mb-3">
              <Lock className="w-4 h-4 text-indigo-400" />
            </div>
            <h3 className="text-sm font-semibold text-white mb-1">OS Keychain Protected</h3>
            <p className="text-xs text-gray-400 leading-relaxed">
              Refresh tokens are saved via Python's keyring library directly into Windows Credential Manager. Zero plain text tokens.
            </p>
          </div>
        </div>
      </main>

      {/* Footer */}
      <footer className="border-t border-gray-800/80 py-6 text-center text-xs text-gray-500">
        <p>Local-First Payment Email Dashboard &bull; Built per Architectural Constraints Specification</p>
      </footer>
    </div>
  );
}
