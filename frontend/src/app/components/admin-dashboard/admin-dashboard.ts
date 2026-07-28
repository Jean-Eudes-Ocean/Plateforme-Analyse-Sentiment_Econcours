import { Component, OnInit, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ChartConfiguration, ChartData } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';

@Component({
  selector: 'app-admin-dashboard',
  standalone: true,
  imports: [CommonModule, FormsModule, BaseChartDirective],
  templateUrl: './admin-dashboard.html',
  styleUrls: ['./admin-dashboard.scss']
})
export class AdminDashboardComponent implements OnInit {

  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  private router = inject(Router);
  private cdr = inject(ChangeDetectorRef);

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
  scrapeStatus: 'idle' | 'scraping' | 'importing' | 'done' | 'error' = 'idle';
  importingCorpus: boolean = false;
  backendError: boolean = false;

  // Progression de la collecte
  scrapeProgress: number = 0;
  scrapeCollected: number = 0;
  scrapeTarget: number = 0;
  scrapeStep: string = '';

  // Analyse de texte manuelle
  manualText: string = '';
  manualResult: any = null;
  manualLoading: boolean = false;
  exportingAnnotation: boolean = false;

  // Modal de configuration de collecte
  showScrapeModal: boolean = false;
  scrapeParams = {
    target:      500,
    maxPosts:    200,
    maxComments: 200,
    eservice:    'e-Concours',
    sinceDays:   0
  };

  // Logs modal
  showLogsModal: boolean = false;
  scrapeLogs: string = '';
  logsInterval: any;

  // Graphiques
  private pollingInterval: any = null;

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
  openScrapeModal() {
    this.showScrapeModal = true;
  }

  closeScrapeModal() {
    this.showScrapeModal = false;
  }

  // Bouton "Actualiser" dans la sidebar (alias pour compatibilité HTML existant)
  triggerScrape() {
    this.openScrapeModal();
  }

  // Lance le scraping avec les paramètres du formulaire (appelé depuis le modal)
  startScraping() {
    this.showScrapeModal = false;
    this.scrapeStatus = 'scraping';
    this.scrapeMessage = 'Démarrage de la collecte...';
    this.cdr.markForCheck();

    this.apiService.triggerScraping(this.scrapeParams).subscribe({
      next: (res: any) => {
        // Le backend a accepté la requête, on commence le polling
        this.scrapeMessage = res.message || 'Collecte démarrée en arrière-plan...';
        this.cdr.markForCheck();
        this.startStatusPolling();
      },
      error: (err: any) => {
        this.scrapeStatus = 'error';
        this.scrapeMessage = err.error?.error || 'Erreur : Impossible de lancer le scraping.';
        this.cdr.markForCheck();
      }
    });
  }

  // Polls /api/scrape/status toutes les 3 secondes
  startStatusPolling() {
    this.stopStatusPolling();
    this.pollingInterval = setInterval(() => {
      this.apiService.getScrapeStatus().subscribe({
        next: (status: any) => {
          this.scrapeMessage = status.message || '';
          if (status.status === 'DONE') {
            this.scrapeStatus = 'done';
            this.scrapeProgress = 100;
            this.stopStatusPolling();
            this.loadDashboardData(); // Recharger les stats
            setTimeout(() => {
              this.scrapeStatus = 'idle';
              this.scrapeMessage = '';
              this.scrapeProgress = 0;
              this.scrapeCollected = 0;
              this.cdr.markForCheck();
            }, 8000);
          } else if (status.status === 'ERROR') {
            this.scrapeStatus = 'error';
            this.stopStatusPolling();
          } else {
            this.scrapeStatus = 'scraping';
            // Mettre à jour la progression
            this.scrapeProgress = status.progress || 0;
            this.scrapeCollected = status.collected || 0;
            this.scrapeTarget = status.target || this.scrapeParams.target;
            this.scrapeStep = status.step || '';
          }
          this.cdr.markForCheck();
        },
        error: () => this.stopStatusPolling()
      });
    }, 3000);
  }

  stopStatusPolling() {
    if (this.pollingInterval) {
      clearInterval(this.pollingInterval);
      this.pollingInterval = null;
    }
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
        this.stopStatusPolling();
        this.scrapeStatus = 'idle';
        this.scrapeMessage = res.message || 'Collecte annulée.';
        this.scrapeProgress = 0;
        this.scrapeCollected = 0;
        this.scrapeStep = '';
        this.cdr.markForCheck();
        setTimeout(() => { this.scrapeMessage = ''; this.cdr.markForCheck(); }, 4000);
      },
      error: () => {
        this.stopStatusPolling();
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

  openLogsModal() {
    this.showLogsModal = true;
    this.fetchLogs();
    this.logsInterval = setInterval(() => {
      if (this.showLogsModal) this.fetchLogs();
    }, 3000);
  }

  closeLogsModal() {
    this.showLogsModal = false;
    if (this.logsInterval) clearInterval(this.logsInterval);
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

  fetchLogs() {
    this.apiService.getScrapeLogs().subscribe({
      next: (res: any) => {
        this.scrapeLogs = res.logs || 'Aucun log disponible.';
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }
}

