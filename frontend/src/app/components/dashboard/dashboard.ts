import { Component, OnInit, OnDestroy, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, ActivatedRoute } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ThemeService } from '../../theme.service';
import { ChartConfiguration, ChartData } from 'chart.js';
import { BaseChartDirective } from 'ng2-charts';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule, FormsModule, BaseChartDirective],
  templateUrl: './dashboard.html',
  styleUrls: ['./dashboard.scss']
})
export class DashboardComponent implements OnInit, OnDestroy {

  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  public themeService = inject(ThemeService);
  private router = inject(Router);
  private cdr = inject(ChangeDetectorRef);

  // Statut de connexion temps réel (SSE)
  isLiveConnected: boolean = false;
  private sseSub: any = null;

  get isDarkMode(): boolean {
    return this.themeService.isDark();
  }

  toggleTheme() {
    this.themeService.toggleTheme();
    this.updateChartThemes(this.isDarkMode);
  }

  // Navigation tabs
  activeTab: string = 'dashboard';
  
  // Dropdown profil
  showUserMenu: boolean = false;

  // Publications page state
  allPublications: any[] = [];
  pubCurrentPage: number = 0;
  pubTotalPages: number = 0;
  pubTotalElements: number = 0;

  // Dashboard recent publications state
  recentPublications: any[] = [];
  recentPage: number = 0;
  hasMoreRecent: boolean = false;
  loadingRecent: boolean = false;

  stats: any = null;
  backendError: boolean = false;

  wordCloudData: {text: string, weight: number, fontSize?: string, color?: string}[] = [];
  wordCloudLoading: boolean = false;
  
  // Causes d'insatisfaction détectées par NLP (Aspect Mining)
  causesInsatisfaction: { sujet: string; label: string; count: number; percentage: number; icon: string }[] = [];

  recommendations: { title: string, desc: string, type: string }[] = [];

  // Filtres
  selectedService: string = 'ALL';
  selectedPeriod: string = 'ALL';

  // Export Modal
  showExportModal: boolean = false;
  exporting: boolean = false;
  exportParams = {
    service: 'ALL',
    period: 'ALL',
    sentiment: 'ALL',
    dateDebut: '',
    dateFin: ''
  };

  // ─── Doughnut Chart (Sentiment Global) ────────────────────────────────────
  public pieChartOptions: ChartConfiguration<'doughnut'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'bottom', labels: { color: '#475569' } }
    }
  };
  public pieChartData: ChartData<'doughnut', number[], string | string[]> = {
    labels: ['Positif', 'Négatif', 'Infos'],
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

  // ─── Line Chart (Évolution Temporelle) ────────────────────────────────────
  public lineChartOptions: ChartConfiguration['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'top', labels: { color: '#475569' } }
    },
    scales: {
      x: { ticks: { color: '#64748b' }, grid: { color: '#e2e8f0' } },
      y: { beginAtZero: true, ticks: { color: '#64748b' }, grid: { color: '#e2e8f0' } }
    }
  };
  public lineChartData: ChartData<'line'> = { labels: [], datasets: [] };

  // User
  userName: string = 'Décideur';
  lastConsultationTime: string = new Date().toLocaleString('fr-FR');

  // Publication filters
  pubSentimentFilter: string = 'ALL';
  pubDateFilter: string = 'ALL';

  private route = inject(ActivatedRoute);

  ngOnInit() {
    this.userName = this.authService.getUserName();
    this.lastConsultationTime = new Date().toLocaleString('fr-FR');
    
    // Lire le paramètre 'tab' depuis l'URL si présent
    this.route.queryParams.subscribe(params => {
      if (params['tab'] === 'publications') {
        this.setTab('publications');
      }
    });

    this.loadDashboardData();

    // Adapter les graphiques au thème clair/sombre
    this.themeService.isDarkMode$.subscribe(isDark => {
      this.updateChartThemes(isDark);
    });

    // Connexion au flux temps réel SSE
    this.connectSse();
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

  setTab(tab: string) {
    this.activeTab = tab;
    if (tab === 'publications') {
      this.loadAllPublications(0);
    }
    this.lastConsultationTime = new Date().toLocaleString('fr-FR');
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

  onFilterChange() {
    this.recentPage = 0;
    this.loadDashboardData();
  }

  openExportModal() {
    this.exportParams = {
      service: this.selectedService,
      period: this.selectedPeriod,
      sentiment: 'ALL',
      dateDebut: '',
      dateFin: ''
    };
    this.showExportModal = true;
  }

  closeExportModal() {
    this.showExportModal = false;
  }

  onPeriodChange() {
    // Auto-fill date inputs when switching to CUSTOM
    if (this.exportParams.period === 'CUSTOM' && !this.exportParams.dateDebut) {
      const today = new Date();
      const thirtyDaysAgo = new Date(today); thirtyDaysAgo.setDate(today.getDate() - 30);
      this.exportParams.dateFin   = today.toISOString().split('T')[0];
      this.exportParams.dateDebut = thirtyDaysAgo.toISOString().split('T')[0];
    }
  }

  exportWithFilters() {
    this.exporting = true;
    let period = this.exportParams.period;
    let dateDebut: string | undefined = undefined;
    let dateFin:   string | undefined = undefined;

    if (period === 'CUSTOM') {
      period = 'ALL';
      dateDebut = this.exportParams.dateDebut || undefined;
      dateFin   = this.exportParams.dateFin   || undefined;
    }

    this.apiService.exportCSV(this.exportParams.service, period, this.exportParams.sentiment, dateDebut, dateFin).subscribe({
      next: (blob) => {
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        // Le nom viendra du Content-Disposition renvoyé par le backend
        a.download = `export_${this.exportParams.service}_${this.exportParams.sentiment}_${period}.csv`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
        this.exporting = false;
        this.closeExportModal();
      },
      error: (err) => {
        this.exporting = false;
        alert('Erreur lors de l\'exportation CSV.');
        console.error(err);
      }
    });
  }

  loadDashboardData() {
    this.backendError = false;

    // BUG FIX 4 : Charger les stats globales
    this.apiService.getStats().subscribe({
      next: (data) => {
        this.stats = data;
        if (data.sentimentGlobal) {
          this.pieChartData = {
            labels: ['Positif', 'Négatif', 'Infos'],
            datasets: [{
              data: [
                data.sentimentGlobal.POSITIF || 0,
                data.sentimentGlobal.NEGATIF || 0,
                data.sentimentGlobal.INFOS || 0
              ],
              backgroundColor: ['#10b981', '#ef4444', '#3b82f6'],
              borderWidth: 0
            }]
          };
        }
        if (data.sentimentByDate) {
          const sentByDate: Record<string, any> = data.sentimentByDate;
          const labels = Object.keys(sentByDate);
          const posData  = labels.map(d => sentByDate[d].POSITIF || 0);
          const negData  = labels.map(d => sentByDate[d].NEGATIF || 0);
          const infData  = labels.map(d => sentByDate[d].INFOS   || 0);
          this.lineChartData = {
            labels,
            datasets: [
              { label: 'Positif',  data: posData, borderColor: '#10b981', backgroundColor: 'rgba(16,185,129,0.08)',  fill: false, tension: 0.4, pointBackgroundColor: '#10b981' },
              { label: 'Négatif',  data: negData, borderColor: '#ef4444', backgroundColor: 'rgba(239,68,68,0.08)',   fill: false, tension: 0.4, pointBackgroundColor: '#ef4444' },
              { label: 'Infos',    data: infData, borderColor: '#3b82f6', backgroundColor: 'rgba(59,130,246,0.08)', fill: false, tension: 0.4, pointBackgroundColor: '#3b82f6' }
            ]
          };
        }
        if (data.causesInsatisfaction) {
          this.causesInsatisfaction = data.causesInsatisfaction.map((c: any) => ({
            ...c,
            icon: this.getAspectIcon(c.sujet)
          }));
        }
        this.cdr.markForCheck();
      },
      error: () => {
        this.backendError = true;
        this.cdr.markForCheck();
      }
    });

    // BUG FIX 4 : Appel séparé pour les stats par service
    this.apiService.getStatsByService().subscribe({
      next: (data: any[]) => {
        if (data && data.length > 0) {
          const services = data.map(d => d.service);
          const pos = data.map(d => d.POSITIF || 0);
          const neg = data.map(d => d.NEGATIF || 0);
          const infos = data.map(d => d.INFOS || 0);
          this.barChartData = {
            labels: services,
            datasets: [
              { data: pos, label: 'Positif', backgroundColor: '#10b981' },
              { data: neg, label: 'Négatif', backgroundColor: '#ef4444' },
              { data: infos, label: 'Infos', backgroundColor: '#3b82f6' }
            ]
          };
          this.cdr.markForCheck();
        }
      },
      error: () => {}
    });

    // BUG FIX 3 : Appel manquant du nuage de mots
    this.loadWordCloud();

    this.loadRecentDashboardPublications();
  }

  loadRecentDashboardPublications() {
    this.loadingRecent = true;
    this.apiService.getRecentPublications(this.recentPage, 10, this.selectedService, 'ALL', this.selectedPeriod).subscribe({
      next: (data: any) => {
        const pubs = data.content || [];
        if (this.recentPage === 0) {
          this.recentPublications = pubs;
        } else {
          this.recentPublications = [...this.recentPublications, ...pubs];
        }
        this.hasMoreRecent = data.hasNext || false;
        this.loadingRecent = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.loadingRecent = false;
        this.cdr.markForCheck();
      }
    });
  }

  loadMoreRecent() {
    if (this.hasMoreRecent && !this.loadingRecent) {
      this.recentPage++;
      this.loadRecentDashboardPublications();
    }
  }

  loadWordCloud() {
    this.wordCloudLoading = true;
    this.apiService.getWordCloudData(this.selectedService, 'NEGATIF').subscribe({
      next: (data) => {
        if (!data || data.length === 0) {
          this.wordCloudData = [];
        } else {
          // Calculer les tailles relatives
          const maxWeight = Math.max(...data.map(d => d.weight));
          const minWeight = Math.min(...data.map(d => d.weight));
          
          this.wordCloudData = data.map(item => {
            // Normaliser entre 1 et 3 rem
            const ratio = (item.weight - minWeight) / (maxWeight - minWeight || 1);
            const size = 1 + (ratio * 2.5); 
            // Couleurs pour les mots (nuances de gris, bleu, rouge selon le thème)
            const colors = ['#475569', '#334155', '#64748b', '#0f172a', '#ef4444', '#f59e0b', '#3b82f6'];
            const color = colors[Math.floor(Math.random() * colors.length)];
            
            return {
              ...item,
              fontSize: `${size}rem`,
              color: color
            };
          });
        }
        this.wordCloudLoading = false;
        this.generateRecommendations();
        this.cdr.markForCheck();
      },
      error: (err) => {
        console.error('Erreur wordcloud:', err);
        this.wordCloudData = [];
        this.wordCloudLoading = false;
        this.recommendations = [];
        this.cdr.markForCheck();
      }
    });
  }

  generateRecommendations() {
    this.recommendations = [];
    if (!this.wordCloudData || this.wordCloudData.length === 0) return;

    // Regrouper les mots-clés extraits du backend
    const topWords = this.wordCloudData.slice(0, 15).map(w => w.text.toLowerCase());

    // Mots clés d'alerte par domaine
    const paymentKeywords = ['paiement', 'payement', 'orange', 'moov', 'coris', 'payé', 'money', 'argent'];
    const connectionKeywords = ['mot', 'passe', 'compte', 'connexion', 'inscrire', 'inscription', 'bloqué', 'mail', 'email'];
    const performanceKeywords = ['lent', 'lenteur', 'bug', 'erreur', 'bloque', 'marche', 'impossible', 'plante'];
    const resultKeywords = ['résultat', 'resultat', 'liste', 'attente', 'publié'];

    // Vérification des intersections
    if (topWords.some(w => connectionKeywords.includes(w))) {
      this.recommendations.push({
        title: 'Simplifier l\'accès et l\'inscription',
        desc: 'Des usagers signalent des difficultés de connexion ou d\'inscription. Vérifiez le système d\'authentification et la récupération de mot de passe.',
        type: 'warning'
      });
    }

    if (topWords.some(w => paymentKeywords.includes(w))) {
      this.recommendations.push({
        title: 'Vérifier les passerelles de paiement',
        desc: 'Des plaintes récurrentes concernent le paiement (Orange Money, Moov, etc.). Assurez-vous de la disponibilité des API financières.',
        type: 'danger'
      });
    }

    if (topWords.some(w => performanceKeywords.includes(w))) {
      this.recommendations.push({
        title: 'Optimiser l\'infrastructure serveur',
        desc: 'La lenteur et les bugs techniques sont souvent mentionnés. Une augmentation des ressources serveurs lors des pics de trafic est conseillée.',
        type: 'danger'
      });
    }

    if (topWords.some(w => resultKeywords.includes(w))) {
      this.recommendations.push({
        title: 'Communiquer sur les résultats',
        desc: 'Une forte attente est perceptible concernant les résultats. Il est recommandé de publier un communiqué officiel sur les délais prévus.',
        type: 'info'
      });
    }

    // Si aucune recommandation spécifique, recommandation générique
    if (this.recommendations.length === 0 && this.wordCloudData.length > 0) {
      this.recommendations.push({
        title: 'Surveillance générale',
        desc: 'Le volume d\'avis négatifs ne montre pas de problème technique critique unifié. Maintenez une surveillance modérée.',
        type: 'success'
      });
    }
  }

  loadAllPublications(page: number = 0) {
    this.apiService.getRecentPublications(page, 30, this.selectedService, this.pubSentimentFilter, this.pubDateFilter).subscribe({
      next: (data: any) => {
        this.allPublications = data.content || [];
        this.pubCurrentPage = data.currentPage || 0;
        this.pubTotalPages = data.totalPages || 1;
        this.pubTotalElements = data.totalElements || this.allPublications.length;
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  onPubFiltersChange() {
    this.loadAllPublications(0);
  }

  calculateSatisfactionRate(): string {
    if (!this.stats?.sentimentGlobal) return '0';
    const s = this.stats.sentimentGlobal;
    const totalOpinion = (s.POSITIF || 0) + (s.NEGATIF || 0);
    if (totalOpinion === 0) return '0';
    return (((s.POSITIF || 0)) / totalOpinion * 100).toFixed(1);
  }

  getNegativeCount(): number {
    return this.stats?.sentimentGlobal?.NEGATIF || 0;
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

    if (this.lineChartOptions?.scales) {
      if (this.lineChartOptions.scales['x']) {
        this.lineChartOptions.scales['x'].ticks = { color: textColor };
        this.lineChartOptions.scales['x'].grid = { color: gridColor };
      }
      if (this.lineChartOptions.scales['y']) {
        this.lineChartOptions.scales['y'].ticks = { color: textColor };
        this.lineChartOptions.scales['y'].grid = { color: gridColor };
      }
    }
    if (this.lineChartOptions?.plugins?.legend?.labels) {
      this.lineChartOptions.plugins.legend.labels.color = textColor;
    }

    this.cdr.markForCheck();
  }
}
