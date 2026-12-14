// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
/**
 * Sunucu kipinde giriş kapısı: parola → 2FA kodu (ya da ilk girişte 2FA kurulumu) → gerekiyorsa parola değişimi.
 * Yerel çekirdekte (masaüstü) giriş yoktur; kapı doğrudan açılır.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertOctagon, Check, Copy, KeyRound, ShieldCheck } from "lucide-react";
import { type FormEvent, type ReactNode, useEffect, useState } from "react";
import { useAuthStatus, useMe } from "@/api/auth";
import { ApiError, post } from "@/api/client";
import { useCore } from "@/api/core";
import type { EnrollBegin, LoginResult, Me } from "@/api/types";
import { SyncLoader } from "@/components/SyncLoader";
import { Button, ErrorNote, Field, Input } from "@/components/ui";
import { tr } from "@/i18n/tr";
import { cn } from "@/lib/cn";
import { APP_VERSION, isOlder } from "@/lib/version";
import { AuthContext } from "./context";

export function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** QR kodu <img> içinde gösterilir: SVG içindeki olası betikler img bağlamında çalışmaz. */
export const svgDataUri = (svg: string) => `data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`;

const groupSecret = (s: string) => (s.match(/.{1,4}/g) ?? [s]).join(" ");

/** Önceki oturumun önbellekteki verisi atılır (aynı tarayıcıda başka kullanıcı giriş yapabilir). */
const notAuthQuery = (q: { queryKey: readonly unknown[] }) => q.queryKey[0] !== "authStatus" && q.queryKey[0] !== "me";

export function AuthShell({ server, children, wide }: { server?: string; children: ReactNode; wide?: boolean }) {
  return (
    // Faz 66: giriş/2FA/parola/bağlanılıyor ekranları HUD zemininde (ızgara + tarama çizgisi, neon kart).
    <div className="hud-auth dark flex h-full items-center justify-center overflow-auto bg-side px-6 py-10">
      <div className="hud-fx-scan" aria-hidden />
      <div className={cn("relative", wide ? "w-full max-w-2xl" : "w-full max-w-sm")}>
        <div className="mb-5 flex items-center justify-center gap-3 text-side-ink">
          <img src="/icon.png" alt="" className="size-10 rounded-xl" />
          <div className="leading-tight">
            <div className="text-base font-semibold">{tr.app.name}</div>
            {server && <div className="text-xs text-side-muted">{tr.auth.serverLabel(server)}</div>}
          </div>
        </div>
        <div className="hud-auth-card rounded-2xl border border-line bg-panel p-6 text-ink shadow-xl">{children}</div>
      </div>
    </div>
  );
}

function Waiting({ text }: { text: string }) {
  // Faz 66: dönen simge yerine aktarım animasyonu.
  return <SyncLoader size="panel" title={text} />;
}

export function AuthGate({ children }: { children: ReactNode }) {
  const { core, setAuthed } = useCore();
  const status = useAuthStatus();
  const loginRequired = status.data?.login_required === true;
  const me = useMe(loginRequired);
  const meError = me.error instanceof ApiError ? me.error : null;
  // Oturum verisi varken geçici bağlantı hatası (401 dışı) uygulamayı kapatmaz; sorgu kendiliğinden yeniden dener.
  const signedOut = me.isError && meError?.status === 401;
  const allowed =
    status.data !== undefined &&
    (!loginRequired || (!signedOut && me.data?.scope === "full" && !me.data.must_change_password));

  useEffect(() => {
    setAuthed(allowed);
  }, [allowed, setAuthed]);

  if (core.state !== "ready") return null;
  const server = core.endpoint.kind === "web" ? window.location.host : hostOf(core.endpoint.baseUrl);
  if (status.isPending) {
    return (
      <AuthShell>
        <Waiting text={tr.auth.connectingServer} />
      </AuthShell>
    );
  }
  // Veri varken arka plandaki yenileme hatası uygulamayı hata ekranına çevirmez.
  const statusData = status.data;
  if (!statusData) return <ServerUnreachable server={server} onRetry={() => void status.refetch()} />;
  if (!loginRequired) {
    return <AuthContext.Provider value={{ server: false, me: null, status: statusData }}>{children}</AuthContext.Provider>;
  }
  if (isOlder(APP_VERSION, statusData.min_client_version)) {
    return (
      <AuthShell server={server}>
        <div className="flex items-center gap-2 font-semibold text-bad">
          <AlertOctagon className="size-5" />
          {tr.auth.outdatedTitle}
        </div>
        <p className="mt-2 text-sm text-muted">{tr.auth.outdatedBody(APP_VERSION, statusData.min_client_version ?? "?", statusData.version)}</p>
        <div className="mt-5 flex flex-wrap gap-2">
          <SwitchLocalButton />
        </div>
      </AuthShell>
    );
  }
  if (signedOut) return <LoginScreen server={server} setupDone={statusData.setup_done} />;
  if (me.isError && !me.data) {
    return <ServerUnreachable server={server} detail={meError?.message} onRetry={() => void me.refetch()} />;
  }
  if (!me.data) {
    return (
      <AuthShell server={server}>
        <Waiting text={tr.auth.checking} />
      </AuthShell>
    );
  }
  if (me.data.scope === "enroll") return <EnrollScreen server={server} />;
  if (me.data.must_change_password) return <ForcedPasswordScreen server={server} me={me.data} />;
  return <AuthContext.Provider value={{ server: true, me: me.data, status: statusData }}>{children}</AuthContext.Provider>;
}

/** Masaüstünde uzak sunucudan yerel çekirdeğe dönüş (giriş yapmadan da). */
function SwitchLocalButton({ variant = "secondary" }: { variant?: "secondary" | "ghost" }) {
  const { bridge } = useCore();
  if (!bridge?.connection.supported) return null;
  return (
    <Button
      type="button"
      variant={variant}
      onClick={async () => {
        const current = await bridge.connection.get();
        await bridge.connection.set({ mode: "local", server_url: current.server_url });
        window.location.reload();
      }}
    >
      {tr.auth.switchLocal}
    </Button>
  );
}

/** Sunucuya ulaşılamıyorken hata paneli yerine aktarım animasyonu ve "Sunucuya bağlanılıyor…" (kendiliğinden yeniden
 * denenir). Ayrıntı (hata iletisi) ipucu olarak üzerine gelince görünür; yeniden deneme ve yerel çekirdeğe dönüş durur. */
function ServerUnreachable({ server, detail, onRetry }: { server: string; detail?: string; onRetry: () => void }) {
  return (
    <AuthShell server={server}>
      <div title={detail ?? tr.auth.unreachableHint}>
        <SyncLoader size="panel" title={tr.auth.connectingServer} hint={tr.auth.autoRetry} />
      </div>
      <div className="mt-4 flex flex-wrap justify-center gap-2">
        <Button variant="ghost" size="sm" onClick={onRetry}>
          {tr.common.retry}
        </Button>
        <SwitchLocalButton variant="ghost" />
      </div>
    </AuthShell>
  );
}

function LoginScreen({ server, setupDone }: { server: string; setupDone: boolean }) {
  const { core, setSessionToken } = useCore();
  const qc = useQueryClient();
  const desktop = core.state === "ready" && core.endpoint.kind === "remote";
  const client = desktop ? "desktop" : "browser";
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");

  const finish = async (r: LoginResult) => {
    if (r.stage === "totp") {
      setChallenge(r.challenge);
      return;
    }
    // Masaüstü: belirteç yalnızca 2FA'sı tamamlanmış (tam) oturumda kalıcı saklanır.
    if (r.token) await setSessionToken(r.token, r.stage === "done");
    setPassword("");
    setCode("");
    qc.removeQueries({ predicate: notAuthQuery });
    await qc.resetQueries({ queryKey: ["me"] });
  };
  const login = useMutation({
    mutationFn: () =>
      post<LoginResult>("/api/auth/login", {
        username: username.trim(),
        password,
        client,
        device_name: desktop ? tr.auth.deviceDesktop : undefined,
      }),
    onSuccess: finish,
  });
  const second = useMutation({
    mutationFn: () => post<LoginResult>("/api/auth/login/totp", { challenge, code: code.trim(), client }),
    onSuccess: finish,
  });

  if (challenge) {
    const submit = (e: FormEvent) => {
      e.preventDefault();
      second.mutate();
    };
    return (
      <AuthShell server={server}>
        <form onSubmit={submit} className="space-y-4">
          <div className="flex items-center gap-2 text-lg font-semibold">
            <ShieldCheck className="size-5 text-accent" />
            {tr.auth.totpTitle}
          </div>
          <p className="text-sm text-muted">{tr.auth.totpHint}</p>
          <Field label={tr.auth.code}>
            <Input
              autoFocus
              inputMode="numeric"
              autoComplete="one-time-code"
              maxLength={20}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="text-center font-mono text-lg tracking-[0.3em]"
            />
          </Field>
          <ErrorNote error={second.error} />
          <div className="flex items-center justify-between gap-2">
            <Button
              type="button"
              variant="ghost"
              onClick={() => {
                setChallenge(null);
                setCode("");
                second.reset();
              }}
            >
              {tr.auth.back}
            </Button>
            <Button type="submit" variant="primary" busy={second.isPending} disabled={code.trim().length < 6}>
              {tr.auth.verify}
            </Button>
          </div>
        </form>
      </AuthShell>
    );
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    login.mutate();
  };
  return (
    <AuthShell server={server}>
      <form onSubmit={submit} className="space-y-4">
        <div className="text-lg font-semibold">{tr.auth.title}</div>
        {!setupDone && (
          <div className="rounded-lg border border-warn/30 bg-warn-soft px-3 py-2 text-sm text-warn">
            <p>{tr.auth.noUsers}</p>
            <code className="mt-1 block font-mono text-xs">{tr.auth.noUsersCommand}</code>
          </div>
        )}
        <Field label={tr.auth.username}>
          <Input autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </Field>
        <Field label={tr.auth.password}>
          <Input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <ErrorNote error={login.error} />
        <Button type="submit" variant="primary" className="w-full" busy={login.isPending} disabled={!username.trim() || !password}>
          {tr.auth.login}
        </Button>
        {desktop && (
          <div className="flex justify-center">
            <SwitchLocalButton variant="ghost" />
          </div>
        )}
      </form>
    </AuthShell>
  );
}

export function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-lg font-semibold">
        <KeyRound className="size-5 text-accent" />
        {tr.auth.recoveryTitle}
      </div>
      <p className="text-sm text-muted">{tr.auth.recoveryIntro}</p>
      <ul className="grid grid-cols-2 gap-2 rounded-lg border border-line bg-panel-2 p-3 font-mono text-sm" aria-label={tr.auth.recoveryTitle}>
        {codes.map((c) => (
          <li key={c}>{c}</li>
        ))}
      </ul>
      <Button
        type="button"
        icon={copied ? <Check className="size-4" /> : <Copy className="size-4" />}
        onClick={() => {
          void navigator.clipboard?.writeText(codes.join("\n")).then(() => setCopied(true));
        }}
      >
        {copied ? tr.auth.copied : tr.auth.copy}
      </Button>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
        {tr.auth.recoverySaved}
      </label>
      <Button type="button" variant="primary" className="w-full" disabled={!saved} onClick={onDone}>
        {tr.auth.continue}
      </Button>
    </div>
  );
}

function EnrollScreen({ server }: { server: string }) {
  const { core, setSessionToken } = useCore();
  const qc = useQueryClient();
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const setup = useMutation({ mutationFn: () => post<EnrollBegin>("/api/auth/2fa/setup") });
  const confirm = useMutation({
    mutationFn: () => post<{ recovery_codes: string[] }>("/api/auth/2fa/confirm", { code: code.trim() }),
    onSuccess: (r) => setCodes(r.recovery_codes),
  });
  const done = async () => {
    // Masaüstü: 2FA kurulunca oturum tam yetkili olur; ancak şimdi Kimlik Bilgisi Yöneticisi'ne yazılır.
    if (core.state === "ready" && core.endpoint.kind === "remote" && core.endpoint.token) {
      await setSessionToken(core.endpoint.token, true);
    }
    await qc.resetQueries({ queryKey: ["me"] });
  };

  if (codes) {
    return (
      <AuthShell server={server}>
        <RecoveryCodes codes={codes} onDone={() => void done()} />
      </AuthShell>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    confirm.mutate();
  };
  return (
    <AuthShell server={server} wide={Boolean(setup.data)}>
      <div className="space-y-4">
        <div className="flex items-center gap-2 text-lg font-semibold">
          <ShieldCheck className="size-5 text-accent" />
          {tr.auth.enrollTitle}
        </div>
        <p className="text-sm text-muted">{tr.auth.enrollIntro}</p>
        {!setup.data ? (
          <>
            <ErrorNote error={setup.error} />
            <Button variant="primary" className="w-full" busy={setup.isPending} onClick={() => setup.mutate()}>
              {tr.auth.enrollStart}
            </Button>
          </>
        ) : (
          <form onSubmit={submit} className="grid gap-5 md:grid-cols-[auto_1fr]">
            <img src={svgDataUri(setup.data.qr_svg)} alt={tr.auth.qrAlt} className="size-52 rounded-lg bg-white p-2" />
            <div className="space-y-3">
              <p className="text-sm">{tr.auth.enrollStep1}</p>
              <div>
                <p className="text-xs text-muted">{tr.auth.enrollManual}</p>
                <code className="mt-1 block break-all rounded-md bg-panel-2 px-2 py-1.5 font-mono text-sm">{groupSecret(setup.data.secret)}</code>
              </div>
              <Field label={tr.auth.enrollStep2}>
                <Input
                  autoFocus
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  maxLength={8}
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  className="font-mono text-lg tracking-[0.3em]"
                />
              </Field>
              <ErrorNote error={confirm.error} />
              <Button type="submit" variant="primary" busy={confirm.isPending} disabled={code.trim().length < 6}>
                {tr.auth.enrollConfirm}
              </Button>
            </div>
          </form>
        )}
      </div>
    </AuthShell>
  );
}

export function PasswordForm({ username, onDone }: { username: string; onDone?: () => void }) {
  const [f, setF] = useState({ current: "", next: "", again: "" });
  const [mismatch, setMismatch] = useState(false);
  const [done, setDone] = useState(false);
  const change = useMutation({
    mutationFn: () => post("/api/auth/password", { current: f.current, new: f.next }),
    onSuccess: () => {
      setF({ current: "", next: "", again: "" });
      setDone(true);
      onDone?.();
    },
  });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setDone(false);
    if (f.next !== f.again) {
      setMismatch(true);
      return;
    }
    setMismatch(false);
    change.mutate();
  };
  return (
    <form onSubmit={submit} className="space-y-3">
      <input type="text" autoComplete="username" value={username} readOnly hidden />
      <Field label={tr.auth.currentPassword}>
        <Input type="password" autoComplete="current-password" value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} />
      </Field>
      <Field label={tr.auth.newPassword} hint={tr.auth.passwordRules}>
        <Input type="password" autoComplete="new-password" value={f.next} onChange={(e) => setF({ ...f, next: e.target.value })} />
      </Field>
      <Field label={tr.auth.newPasswordAgain} error={mismatch ? tr.auth.passwordMismatch : null}>
        <Input type="password" autoComplete="new-password" value={f.again} onChange={(e) => setF({ ...f, again: e.target.value })} />
      </Field>
      <ErrorNote error={change.error} />
      {done && <p className="text-sm text-ok">{tr.auth.passwordChanged}</p>}
      <Button type="submit" variant="primary" busy={change.isPending} disabled={!f.current || !f.next || !f.again}>
        {tr.auth.passwordChange}
      </Button>
    </form>
  );
}

function ForcedPasswordScreen({ server, me }: { server: string; me: Me }) {
  const qc = useQueryClient();
  return (
    <AuthShell server={server}>
      <div className="space-y-4">
        <div className="text-lg font-semibold">{tr.auth.passwordTitle}</div>
        <p className="text-sm text-muted">{tr.auth.passwordForcedIntro}</p>
        <PasswordForm username={me.username} onDone={() => void qc.resetQueries({ queryKey: ["me"] })} />
      </div>
    </AuthShell>
  );
}

/** Çıkış: sunucudaki oturum kapatılır, masaüstündeki kayıtlı belirteç silinir, önbellekteki veriler atılır. */
export function useLogout() {
  const { setSessionToken, setAuthed } = useCore();
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      try {
        await post("/api/auth/logout");
      } catch {
        /* oturum zaten düşmüş olabilir */
      }
    },
    onSettled: async () => {
      setAuthed(false);
      await setSessionToken(null, false);
      qc.removeQueries({ predicate: notAuthQuery });
      await qc.resetQueries({ queryKey: ["me"] });
    },
  });
}
