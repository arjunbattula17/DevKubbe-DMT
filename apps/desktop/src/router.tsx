// SPDX-License-Identifier: MIT
// Copyright (c) 2025-2026 DMT (Dijitalde Müslümanlar Topluluğu) and DevKubbe contributors
import { createHashRouter, Navigate } from "react-router";
import { Layout } from "@/components/Layout";
import { DashboardPage } from "@/features/dashboard/DashboardPage";
import { MenuSettings } from "@/features/system/MenuSettings";
import { SettingsLayout } from "@/features/system/SettingsLayout";
import * as Settings from "@/features/system/SettingsPage";
import { SoundSettingsCard } from "@/features/system/SoundSettings";
import { WidgetPage } from "@/features/system/WidgetPage";

// Hash yönlendirme: Tauri'de sayfa yenilendiğinde 404 olmaz.
// Faz 85: ana pakette yalnız açılış ekranı (Genel Bakış), kabuk ve Ayarlar düzeni kalır; diğer sayfalar açılınca yüklenir.
// Proje ayrıntısı statik içe aktarılınca Bulgular ve Ekip sayfalarını da ana pakete çekiyordu (tembel yükleme etkisizdi).
export const router = createHashRouter([
  // Masaüstü widget'ı: Layout dışında, ayrı küçük pencerenin sayfası (bkz. src-tauri widget.rs).
  { path: "/widget", element: <WidgetPage /> },
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <DashboardPage /> },
      { path: "takvim", lazy: async () => ({ Component: (await import("@/features/calendar/CalendarPage")).CalendarPage }) },
      // "Bugün" kaldırıldı (Faz 64): eski bağlantılar (widget, bildirim) Bulgular ve Görevler'e gider.
      { path: "bugun", element: <Navigate to="/bulgular" replace /> },
      { path: "kontrol-kuyrugu", lazy: async () => ({ Component: (await import("@/features/findings/QueuePage")).QueuePage }) },
      // Faz 64: Bulgular ve Görevler tek sayfa (sekmeler: kümeler, bulgular, görevler).
      { path: "bulgular", lazy: async () => ({ Component: (await import("@/features/findings/WorkPage")).WorkPage }) },
      { path: "gorevler", element: <Navigate to="/bulgular?sekme=gorevler" replace /> },
      // Proje ayrıntısı tam genişlikte, Ayarlar düzeninin dışında.
      { path: "projeler/:id", lazy: async () => ({ Component: (await import("@/features/projects/ProjectDetailPage")).ProjectDetailPage }) },
      // Faz 48: Uygulamalar (Google Play / App Store resmi hesapları).
      { path: "uygulamalar", lazy: async () => ({ Component: (await import("@/features/apps/AppsPage")).AppsPage }) },
      { path: "uygulamalar/:id", lazy: async () => ({ Component: (await import("@/features/apps/AppDetailPage")).AppDetailPage }) },
      // Terminaller: xterm ayrı parçada (yalnız açılınca yüklenir).
      { path: "terminaller", lazy: async () => ({ Component: (await import("@/features/terminal/TerminalPage")).TerminalPage }) },
      { path: "yayin", lazy: async () => ({ Component: (await import("@/features/localrepo/ReleasePage")).ReleasePage }) },
      { path: "blog", lazy: async () => ({ Component: (await import("@/features/blog/BlogPage")).BlogPage }) },
      // Faz 69: Blog Merkezi'nin alt sayfası — Gündem Radarı (umre/hac haberleri → makale önerileri).
      { path: "gundem", lazy: async () => ({ Component: (await import("@/features/blog/radar/RadarPage")).RadarPage }) },
      { path: "bekleyen-commit", element: <Navigate to="/yayin" replace /> },
      { path: "isler", lazy: async () => ({ Component: (await import("@/features/system/JobsPage")).JobsPage }) },
      { path: "bildirimler", lazy: async () => ({ Component: (await import("@/features/system/NotificationsPage")).NotificationsPage }) },
      { path: "sistem", lazy: async () => ({ Component: (await import("@/features/system/HealthPage")).HealthPage }) },
      // Faz 83: Kurulum (projeler, kurallar, Search Console, sunucu, araçlar, güncelleme; her başlık tek başına).
      { path: "kurulum", lazy: async () => ({ Component: (await import("@/features/setup/SetupPage")).SetupPage }) },
      // Ayarlar (Faz 64): solda bölüm menüsü. Projeler, Kullanıcılar, Claude, Kurallar, Stratejiler, Yedekler ve
      // Denetim Kaydı eski adreslerinde kalır ama bu düzenin içinde çizilir (bkz. settingsMenu.ts).
      {
        element: <SettingsLayout />,
        children: [
          { path: "ayarlar", element: null },
          { path: "ayarlar/genel", element: <Settings.GeneralSettings /> },
          { path: "ayarlar/menu", element: <MenuSettings /> },
          { path: "ayarlar/bildirimler", element: <Settings.NotificationSettings sounds={<SoundSettingsCard />} /> },
          { path: "ayarlar/tarama", element: <Settings.CrawlSettings /> },
          { path: "ayarlar/indeksleme", element: <Settings.IndexingSettings /> },
          { path: "ayarlar/baglantilar", element: <Settings.ConnectionsSettings /> },
          { path: "ayarlar/sunucu", element: <Settings.ServerSettings /> },
          { path: "ayarlar/guncellemeler", element: <Settings.UpdatesSettings /> },
          { path: "ayarlar/hakkinda", element: <Settings.AboutSettings /> },
          // Ayarlar içindeki eski adresli bölümlerin /ayarlar/<bölüm> karşılığı.
          { path: "ayarlar/projeler", element: <Navigate to="/projeler" replace /> },
          { path: "ayarlar/kullanicilar", element: <Navigate to="/kullanicilar" replace /> },
          { path: "ayarlar/claude", element: <Navigate to="/claude" replace /> },
          { path: "ayarlar/kurallar", element: <Navigate to="/kurallar" replace /> },
          { path: "ayarlar/stratejiler", element: <Navigate to="/stratejiler" replace /> },
          { path: "ayarlar/yedekler", element: <Navigate to="/yedekler" replace /> },
          { path: "ayarlar/denetim", element: <Navigate to="/denetim" replace /> },
          { path: "ayarlar/*", element: <Navigate to="/ayarlar/genel" replace /> },
          { path: "projeler", lazy: async () => ({ Component: (await import("@/features/projects/ProjectsPage")).ProjectsPage }) },
          { path: "projeler/kesif", lazy: async () => ({ Component: (await import("@/features/discovery/DiscoveryPage")).DiscoveryPage }) },
          { path: "yedekler", lazy: async () => ({ Component: (await import("@/features/system/BackupsPage")).BackupsPage }) },
          { path: "denetim", lazy: async () => ({ Component: (await import("@/features/system/AuditPage")).AuditPage }) },
          { path: "claude", lazy: async () => ({ Component: (await import("@/features/claude/ClaudePage")).ClaudePage }) },
          // Sunucu kipine özgü ekranlar ayrı parçada (yerel kullanımda hiç yüklenmez).
          { path: "hesap", lazy: async () => ({ Component: (await import("@/features/account/AccountPage")).AccountPage }) },
          { path: "kullanicilar", lazy: async () => ({ Component: (await import("@/features/account/UsersPage")).UsersPage }) },
          // Strateji ekranları (CodeMirror dahil) ayrı parçada; yalnızca açıldığında yüklenir.
          { path: "stratejiler", lazy: async () => ({ Component: (await import("@/features/strategies/StrategiesPage")).StrategiesPage }) },
          { path: "stratejiler/:key", lazy: async () => ({ Component: (await import("@/features/strategies/StrategyDetailPage")).StrategyDetailPage }) },
          // Kural ekranları (Laboratuvar dahil) ayrı parçada.
          { path: "kurallar", lazy: async () => ({ Component: (await import("@/features/rules/RulesPage")).RulesPage }) },
          { path: "kurallar/:key", lazy: async () => ({ Component: (await import("@/features/rules/RuleDetailPage")).RuleDetailPage }) },
        ],
      },
      // Tarayıcı: sayfa ayrıntısı ve tüm projelerin değişiklik akışı.
      { path: "sayfalar/:id", lazy: async () => ({ Component: (await import("@/features/crawl/PageDetailPage")).PageDetailPage }) },
      { path: "degisiklikler", lazy: async () => ({ Component: (await import("@/features/crawl/ChangesPage")).ChangesPage }) },
      { path: "ekip", lazy: async () => ({ Component: (await import("@/features/team/TeamPage")).TeamPage }) },
      { path: "indeksleme", lazy: async () => ({ Component: (await import("@/features/indexing/IndexingPage")).IndexingPage }) },
      // Faz 29: Search Console sayfası Trafik'e dönüştü (gsc-panel paneli + widget'ı tek sayfada).
      { path: "trafik", lazy: async () => ({ Component: (await import("@/features/gsc/TrafficPage")).TrafficPage }) },
      { path: "search-console", element: <Navigate to="/trafik" replace /> },
      // Tüm projeler özeti: her satır bir proje, ayrıntı projenin ilgili sekmesinde.
      { path: "gorseller", lazy: async () => ({ Component: (await import("@/features/overview/OverviewPages")).ImagesOverviewPage }) },
      // Faz 64: Güvenlik, Performans, GEO ve UI Testleri tek sayfada (Site Kontrolleri); eski adresler sekmeye gider.
      { path: "kontroller", lazy: async () => ({ Component: (await import("@/features/overview/SiteChecksPage")).SiteChecksPage }) },
      { path: "guvenlik", element: <Navigate to="/kontroller" replace /> },
      { path: "performans", element: <Navigate to="/kontroller?sekme=performans" replace /> },
      { path: "geo", element: <Navigate to="/kontroller?sekme=geo" replace /> },
      { path: "ui-testleri", element: <Navigate to="/kontroller?sekme=ui" replace /> },
      // Faz 56: SEO Çalışmaları (çalışma notu + proje çizelgesi).
      // Faz 59: Gelen Mesajlar (sitelerin iletişim/talep formları tek listede).
      { path: "gelen-mesajlar", lazy: async () => ({ Component: (await import("@/features/inbox/InboxPage")).InboxPage }) },
      // Mail Yönetimi kaldırıldı (kullanıcı kararı, 0.8.7): eski adresler ana sayfaya gider.
      ...["mail", "kampanyalar", "kampanyalar/:id", "aboneler", "mail-listeleri", "geri-donenler", "mail-baglanti"]
        .map((path) => ({ path, element: <Navigate to="/" replace /> })),
      { path: "seo-calismalari", lazy: async () => ({ Component: (await import("@/features/seowork/SeoWorkPage")).SeoWorkPage }) },
      { path: "raporlar", lazy: async () => ({ Component: (await import("@/features/overview/ReportsPage")).ReportsPage }) },
    ],
  },
]);
