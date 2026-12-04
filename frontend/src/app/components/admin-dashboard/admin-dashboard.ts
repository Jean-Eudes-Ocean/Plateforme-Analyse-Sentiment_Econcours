import { Component, OnInit, OnDestroy, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ThemeService } from '../../theme.service';
import { ChartConfiguration, ChartData } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';

@Component({
  selector: 'app-admin-dashboard',
  standalone: true,
  imports: [CommonModule, FormsModule, BaseChartDirective, RouterModule],
  templateUrl: './admin-dashboard.html',
  styleUrls: ['./admin-dashboard.scss']
})
export class AdminDashboardComponent implements OnInit, OnDestroy {

  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  public themeService = inject(ThemeService);
  private router = inject(Router);
  private cdr = inject(ChangeDetectorRef);

  isLiveConnected: boolean = false;
  private sseSub: any = null;

  get isDarkMode(): boolean {
    return this.themeService.isDark();
  }

  toggleTheme() {
    this.themeService.toggleTheme();
    this.updateChartThemes(this.isDarkMode);
  }

  showUserMenu: boolean = false;

  stats: any = null;
  recentPublications: any[] = [];
  groupedPublications: { label: string; isToday: boolean; publications: any[] }[] = [];
  totalElements: number = 0;
  currentPage: number = 0;
  hasMore: boolean = false;
  isLoadingMore: boolean = false;

  activeConfig: any = null;
  usageStats = { connections: 0, apiRequests: 0 };
  scrapeMessage: string = '';
  scrapeStatus: 'idle' | 'running' | 'scraping' | 'importing' | 'done' | 'error' = 'idle';
  budgetEpuise: boolean = false;
  planificationSuspendue: boolean = false;
  importingCorpus: boolean = false;
  backendError: boolean = false;

  // Progression de la collecte (temps réel via SSE uniquement)
  scrapeProgress: number = 0;
  scrapeCollected: number = 0;
  scrapeTarget: number = 0;
  scrapeStep: string = '';

  // Analyse de texte manuelle
  manualText: string = '';
  manualResult: any = null;
  manualLoading: boolean = false;
  exportingAnnotation: boolean = false;

  // Graphiques

  // ─── Doughnut Chart (Sentiment Global) ────────────────────────────────────
  public pieChartOptions: ChartConfiguration<'doughnut'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom', labels: { color: '#475569' } }
    }
  };
  public pieChartData: ChartData<'doughnut', number[], string | string[]> = {
    labels: ['Positif', 'Neutre', 'Négatif'],
    datasets: []
  };

  // ─── Bar Chart (Sentiment par Service) ────────────────────────────────────
  public barChartOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    scales: {
      x: { ticks: { color: '#64748b' }, grid: { color: '#e2e8f0' } },
      y: { ticks: { color: '#64748b' }, grid: { color: '#e2e8f0' } }
    },
    plugins: {
      legend: { position: 'top', labels: { color: '#475569' } }
    }
  };
  public barChartData: ChartData<'bar'> = {
    labels: [],
    datasets: []
  };

  public lineChartData: ChartData<'line'> = { labels: [], datasets: [] };
  public lineChartOptions: ChartConfiguration['options'] = {
    responsive: true, maintainAspectRatio: false,
    plugins: { legend: { position: 'bottom' } },
    scales: { y: { beginAtZero: true } }
  };

  public sourceChartData: ChartData<'doughnut'> = { labels: [], datasets: [] };

  ngOnInit() {
    this.loadDashboardData();
    this.loadScrapeBannerState();
    this.themeService.isDarkMode$.subscribe(isDark => {
      this.updateChartThemes(isDark);
    });
    this.connectSse();
  }

  loadScrapeBannerState() {
    this.apiService.getScrapeStatus().subscribe({
      next: (st: any) => {
        this.budgetEpuise = Boolean(st?.budgetEpuise);
        this.planificationSuspendue = Boolean(st?.planificationSuspendue);
        const s = (st?.status || '').toUpperCase();
        if (s === 'RUNNING') {
          this.scrapeStatus = 'running';
          this.scrapeMessage = st?.message || '';
        }
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  ngOnDestroy() {
    if (this.sseSub) {
      this.sseSub.unsubscribe();
    }
  }

  connectSse() {
    try {
      this.sseSub = this.apiService.getServerSentEvents().subscribe({
        next: (msg: any) => {
          this.isLiveConnected = true;
          if (msg && msg.event === 'data_updated') {
            this.loadDashboardData();
            this.loadScrapeBannerState();
          } else if (msg && msg.event === 'schedule_suspended') {
            this.planificationSuspendue = true;
          } else if (msg && msg.event === 'scrape_status') {
            const rawStatus = (msg.data?.status || '').toUpperCase();
            if (rawStatus === 'RUNNING') {
              this.scrapeStatus = 'running';
            } else if (rawStatus === 'DONE') {
              this.scrapeStatus = 'done';
              this.scrapeProgress = 100;
              this.loadDashboardData();
            } else if (rawStatus === 'ERROR') {
              this.scrapeStatus = 'error';
            } else if (rawStatus === 'IDLE' || rawStatus === 'CANCELLED') {
              this.scrapeStatus = 'idle';
            }

            if (msg.data?.message) this.scrapeMessage = msg.data.message;
            if (msg.data?.step) this.scrapeStep = msg.data.step;
            if (msg.data?.progress !== undefined && msg.data?.progress !== null) {
              this.scrapeProgress = Number(msg.data.progress);
            }
            if (msg.data?.collected !== undefined && msg.data?.collected !== null) {
              this.scrapeCollected = Number(msg.data.collected);
            }
            if (msg.data?.target) {
              this.scrapeTarget = Number(msg.data.target);
            }
          }
          this.cdr.markForCheck();
        },
        error: () => {
          this.isLiveConnected = false;
          this.cdr.markForCheck();
        }
      });
    } catch (e) {
      this.isLiveConnected = false;
    }
  }

  isScrapingActive(): boolean {
    return this.scrapeStatus === 'running' || this.scrapeStatus === 'scraping' || this.scrapeStatus === 'importing';
  }

  toggleUserMenu() {
    this.showUserMenu = !this.showUserMenu;
  }

  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent) {
    const target = event.target as HTMLElement;
    if (!target.closest('.user-profile')) {
      this.showUserMenu = false;
    }
  }

  logout() {
    this.authService.logout();
    this.router.navigate(['/login']);
  }

  loadDashboardData() {
    this.backendError = false;

    this.apiService.getStats().subscribe({
      next: (data) => {
        this.stats = data;
        if (data.sentimentGlobal) {
          this.pieChartData = {
            labels: ['Positif', 'Neutre', 'Négatif', 'Infos'],
            datasets: [{
              data: [
                data.sentimentGlobal.POSITIF || 0,
                data.sentimentGlobal.NEUTRE || 0,
                data.sentimentGlobal.NEGATIF || 0,
                data.sentimentGlobal.INFOS || 0
              ],
              backgroundColor: ['#10b981', '#f59e0b', '#ef4444', '#3b82f6'],
              borderWidth: 0
            }]
          };
        }
        if (data.volumeBySource) {
          this.sourceChartData = {
            labels: Object.keys(data.volumeBySource),
            datasets: [{
              data: Object.values(data.volumeBySource),
              backgroundColor: ['#3b82f6', '#14b8a6', '#f59e0b', '#8b5cf6'],
              borderWidth: 0
            }]
          };
        }

        if (data.volumeByDate) {
          this.lineChartData = {
            labels: Object.keys(data.volumeByDate),
            datasets: [{
              label: 'Volume de collecte',
              data: Object.values(data.volumeByDate),
              borderColor: '#3b82f6',
              backgroundColor: 'rgba(59, 130, 246, 0.1)',
              fill: true,
              tension: 0.4
            }]
          };
        }
        this.cdr.markForCheck();
      },
      error: () => {
        this.backendError = true;
        this.cdr.markForCheck();
      }
    });

    this.apiService.getConfigurations().subscribe({
      next: (configs) => {
        if (configs && configs.length > 0) {
          this.activeConfig = configs[0];
          this.cdr.markForCheck();
        }
      }
    });

    this.apiService.getStatsByService().subscribe({
      next: (data: any[]) => {
        this.barChartData = {
          labels: data.map(d => d.service),
          datasets: [
            { data: data.map(d => d.POSITIF || 0), label: 'Positif', backgroundColor: '#10b981' },
            { data: data.map(d => d.NEUTRE || 0), label: 'Neutre', backgroundColor: '#f59e0b' },
            { data: data.map(d => d.NEGATIF || 0), label: 'Négatif', backgroundColor: '#ef4444' },
            { data: data.map(d => d.INFOS || 0), label: 'Infos', backgroundColor: '#3b82f6' }
          ]
        };
        this.cdr.markForCheck();
      },
      error: (err) => console.error('Erreur API getStatsByService:', err)
    });

    this.apiService.getRecentPublications(0, 20).subscribe({
      next: (data: any) => {
        // Nouveau format paginé
        const pubs = data.content || data || [];
        this.recentPublications = pubs;
        this.totalElements = data.totalElements || pubs.length;
        this.currentPage = 0;
        this.hasMore = data.hasNext || false;
        this.groupedPublications = this.groupByDate(this.recentPublications);
        this.cdr.markForCheck();
      },
      error: (err: any) => console.error('Erreur API getRecentPublications:', err)
    });
  }

  // Charge une page supplémentaire de publications et les concatène
  loadMorePublications() {
    if (this.isLoadingMore || !this.hasMore) return;
    this.isLoadingMore = true;
    this.cdr.markForCheck();

    const nextPage = this.currentPage + 1;
    this.apiService.getRecentPublications(nextPage, 20).subscribe({
      next: (data: any) => {
        const newPubs = data.content || [];
        this.recentPublications = [...this.recentPublications, ...newPubs];
        this.totalElements = data.totalElements || this.recentPublications.length;
        this.currentPage = nextPage;
        this.hasMore = data.hasNext || false;
        this.isLoadingMore = false;
        this.groupedPublications = this.groupByDate(this.recentPublications);
        this.cdr.markForCheck();
      },
      error: () => {
        this.isLoadingMore = false;
        this.cdr.markForCheck();
      }
    });
  }

  // Regroupe les publications par date (Aujourd'hui / Hier / date formatée)
  groupByDate(publications: any[]): { label: string; isToday: boolean; publications: any[] }[] {
    const groups = new Map<string, any[]>();
    const now = new Date();
    const todayStr = now.toDateString();
    const yesterday = new Date(now);
    yesterday.setDate(yesterday.getDate() - 1);
    const yesterdayStr = yesterday.toDateString();

    for (const pub of publications) {
      const dateCollecte = pub.dateCollecte ? new Date(pub.dateCollecte) : new Date();
      const dateStr = dateCollecte.toDateString();
      let label: string;
      if (dateStr === todayStr) {
        label = 'Aujourd\'hui';
      } else if (dateStr === yesterdayStr) {
        label = 'Hier';
      } else {
        label = dateCollecte.toLocaleDateString('fr-FR', { day: '2-digit', month: 'short', year: 'numeric' });
      }
      if (!groups.has(label)) groups.set(label, []);
      groups.get(label)!.push(pub);
    }

    return Array.from(groups.entries()).map(([label, pubs]) => ({
      label,
      isToday: label === 'Aujourd\'hui',
      publications: pubs
    }));
  }

  calculateSatisfactionRate(): number {
    if (!this.stats?.sentimentGlobal) return 0;
    const pos = this.stats.sentimentGlobal.POSITIF || 0;
    const neg = this.stats.sentimentGlobal.NEGATIF || 0;
    const totalOpinion = pos + neg;
    if (totalOpinion === 0) return 0;
    return Math.round((pos / totalOpinion) * 100);
  }

  getNegativeCount(): number {
    return this.stats?.sentimentGlobal?.NEGATIF || 0;
  }

  // Ouvre le modal de configuration avant de lancer
  // Lance une collecte incrémentale directe ou ouvre la supervision Collecte
  startQuickCollect() {
    this.router.navigate(['/admin/collecte']);
  }

  // Réinitialiser la base de données (publications + analyses)
  resetData() {
    if (!confirm('Attention ! Cette action supprimera TOUTES les publications et analyses de la base de données. Continuer ?')) return;
    this.apiService.resetData().subscribe({
      next: (res: any) => {
        this.scrapeMessage = res.message || 'Base de données réinitialisée.';
        this.scrapeStatus = 'done';
        this.scrapeProgress = 0;
        this.scrapeCollected = 0;
        this.loadDashboardData();
        this.cdr.markForCheck();
        setTimeout(() => {
          this.scrapeStatus = 'idle';
          this.scrapeMessage = '';
          this.cdr.markForCheck();
        }, 5000);
      },
      error: () => {
        this.scrapeMessage = 'Erreur lors de la réinitialisation.';
        this.scrapeStatus = 'error';
        this.cdr.markForCheck();
      }
    });
  }

  // Annuler la collecte en cours
  cancelScraping() {
    this.apiService.cancelScraping().subscribe({
      next: (res: any) => {
        this.scrapeStatus = 'idle';
        this.scrapeMessage = res.message || 'Collecte annulée.';
        this.scrapeProgress = 0;
        this.scrapeCollected = 0;
        this.scrapeStep = '';
        this.cdr.markForCheck();
        setTimeout(() => { this.scrapeMessage = ''; this.cdr.markForCheck(); }, 4000);
      },
      error: () => {
        this.scrapeStatus = 'idle';
        this.cdr.markForCheck();
      }
    });
  }

  // Import direct du corpus annoté
  importCorpus() {
    this.importingCorpus = true;
    this.scrapeMessage = "Import et analyse du corpus en cours...";
    this.scrapeStatus = 'importing';
    this.cdr.markForCheck();

    this.apiService.importCorpus().subscribe({
      next: (res) => {
        this.importingCorpus = false;
        this.scrapeStatus = 'done';
        this.scrapeMessage = res.message || `Terminé ! ${res.imported || 0} commentaires importés.`;
        this.cdr.markForCheck();
        this.loadDashboardData();
        setTimeout(() => {
          this.scrapeStatus = 'idle';
          this.scrapeMessage = '';
          this.cdr.markForCheck();
        }, 6000);
      },
      error: () => {
        this.importingCorpus = false;
        this.scrapeStatus = 'error';
        this.scrapeMessage = 'Erreur lors de l\'import du corpus.';
        this.cdr.markForCheck();
      }
    });
  }

  // Analyse manuelle d'un texte
  analyzeManualText() {
    if (!this.manualText.trim()) return;
    this.manualLoading = true;
    this.manualResult = null;
    this.cdr.markForCheck();

    this.apiService.analyzeText(this.manualText).subscribe({
      next: (res) => {
        this.manualResult = res;
        this.manualLoading = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.manualResult = { error: 'Erreur lors de l\'analyse.' };
        this.manualLoading = false;
        this.cdr.markForCheck();
      }
    });
  }

  trackByGroup(index: number, group: any): string {
    return group.label;
  }

  trackByPub(index: number, pub: any): any {
    return pub.id;
  }

  exportForAnnotation() {
    this.exportingAnnotation = true;
    this.apiService.exportForAnnotation().subscribe({
      next: (blob: Blob) => {
        const today = new Date().toISOString().slice(0, 10);
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `annotation_${today}.csv`;
        a.click();
        window.URL.revokeObjectURL(url);
        this.exportingAnnotation = false;
        this.cdr.markForCheck();
      },
      error: () => {
        alert('Erreur lors de l\'export. Assurez-vous d\'avoir lancé une collecte au préalable.');
        this.exportingAnnotation = false;
        this.cdr.markForCheck();
      }
    });
  }

  hasAspect(sujet: string, polarite?: string): boolean {
    const pol = (polarite || '').toUpperCase();
    if (pol === 'NEUTRE') return false;
    if (!sujet || sujet === 'GENERAL') {
      return pol === 'NEGATIF';
    }
    return true;
  }

  getAspectIcon(sujet: string, polarite?: string): string {
    const pol = (polarite || '').toUpperCase();
    if (pol === 'POSITIF') return '✨';
    if (pol === 'INFOS') return 'ℹ️';
    switch (sujet) {
      case 'PAIEMENT': return '💳';
      case 'RECEPISSE': return '📄';
      case 'SERVEUR_PERF': return '⚡';
      case 'DOSSIER_CRITERES': return '📁';
      case 'INFORMATION_DATES': return '📢';
      default: return '⚠️';
    }
  }

  formatSujet(sujet: string, polarite?: string): string {
    const pol = (polarite || '').toUpperCase();
    if (!sujet || sujet === 'GENERAL') {
      return pol === 'NEGATIF' ? 'Plainte générale' : '—';
    }
    let label = sujet;
    switch (sujet) {
      case 'PAIEMENT': label = 'Paiement (792F)'; break;
      case 'RECEPISSE': label = 'Récépissé'; break;
      case 'SERVEUR_PERF': label = 'Serveur / Lenteur'; break;
      case 'DOSSIER_CRITERES': label = 'Dossiers / Critères'; break;
      case 'INFORMATION_DATES': label = 'Dates / Calendrier'; break;
      default: label = sujet;
    }
    if (pol === 'NEGATIF') return label;
    if (pol === 'INFOS') return `Info : ${label}`;
    if (pol === 'POSITIF') return `Succès : ${label}`;
    return label;
  }

  getAspectBadgeClass(sujet: string, polarite?: string): string {
    const pol = (polarite || '').toUpperCase();
    if (pol === 'POSITIF') return 'aspect-positif';
    if (pol === 'INFOS') return 'aspect-infos';
    switch (sujet) {
      case 'PAIEMENT': return 'aspect-paiement';
      case 'RECEPISSE': return 'aspect-recepisse';
      case 'SERVEUR_PERF': return 'aspect-serveur';
      case 'DOSSIER_CRITERES': return 'aspect-dossier';
      case 'INFORMATION_DATES': return 'aspect-dates';
      default: return 'aspect-general';
    }
  }

  updateChartThemes(isDark: boolean) {
    const textColor = isDark ? '#94a3b8' : '#475569';
    const gridColor = isDark ? 'rgba(255, 255, 255, 0.08)' : '#e2e8f0';

    if (this.pieChartOptions?.plugins?.legend?.labels) {
      this.pieChartOptions.plugins.legend.labels.color = textColor;
    }

    if (this.barChartOptions?.scales) {
      if (this.barChartOptions.scales['x']) {
        this.barChartOptions.scales['x'].ticks = { color: textColor };
        this.barChartOptions.scales['x'].grid = { color: gridColor };
      }
      if (this.barChartOptions.scales['y']) {
        this.barChartOptions.scales['y'].ticks = { color: textColor };
        this.barChartOptions.scales['y'].grid = { color: gridColor };
      }
    }
    if (this.barChartOptions?.plugins?.legend?.labels) {
      this.barChartOptions.plugins.legend.labels.color = textColor;
    }

    this.cdr.markForCheck();
  }
}

