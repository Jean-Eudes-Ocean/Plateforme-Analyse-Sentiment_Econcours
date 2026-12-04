import { Component, OnInit, OnDestroy, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterModule } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ThemeService } from '../../theme.service';

interface CollecteStep {
  key: string;
  label: string;
}

@Component({
  selector: 'app-collecte',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './collecte.html',
  styleUrls: ['./collecte.scss']
})
export class CollecteComponent implements OnInit, OnDestroy {
  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  public themeService = inject(ThemeService);
  private router = inject(Router);
  private cdr = inject(ChangeDetectorRef);

  readonly steps: CollecteStep[] = [
    { key: 'DECOUVERTE', label: 'Découverte' },
    { key: 'SELECTION', label: 'Sélection' },
    { key: 'COMMENTAIRES', label: 'Commentaires' },
    { key: 'ANALYSE', label: 'Analyse' },
    { key: 'ENREGISTREMENT', label: 'Enregistrement' }
  ];

  isLiveConnected = false;
  showUserMenu = false;
  private sseSub: any = null;
  private elapsedTimer: any = null;

  statusData: any = null;
  jobs: any[] = [];
  loading = true;
  triggering = false;
  elapsedSeconds = 0;
  errorMsg = '';

  // Panneau discret « Importer l'historique » (mode HISTORIQUE)
  showHistorique = false;
  historiqueDepuis = '';
  historiquePlafondUsd: number | null = 0.50;

  get isDarkMode(): boolean {
    return this.themeService.isDark();
  }

  toggleTheme() {
    this.themeService.toggleTheme();
  }

  get adminName(): string {
    return this.authService.getUserName() || 'Administrateur';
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

  ngOnInit() {
    const d = new Date();
    d.setDate(d.getDate() - 30);
    this.historiqueDepuis = d.toISOString().slice(0, 10);

    this.refreshState();
    this.connectSse();
  }

  ngOnDestroy() {
    if (this.sseSub) this.sseSub.unsubscribe();
    this.stopElapsedTimer();
  }

  refreshState() {
    this.apiService.getScrapeStatus().subscribe({
      next: (st) => {
        this.statusData = st;
        this.loading = false;
        this.syncElapsedTimer();
        this.cdr.markForCheck();
      },
      error: () => {
        this.loading = false;
        this.errorMsg = 'Impossible de joindre le serveur de collecte.';
        this.cdr.markForCheck();
      }
    });

    this.loadJobs();
  }

  loadJobs() {
    this.apiService.getScrapeJobs().subscribe({
      next: (list) => {
        this.jobs = list || [];
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  connectSse() {
    try {
      this.sseSub = this.apiService.getServerSentEvents().subscribe({
        next: (msg: any) => {
          this.isLiveConnected = true;
          if (msg?.event === 'scrape_status') {
            this.statusData = { ...(this.statusData || {}), ...msg.data };
            this.syncElapsedTimer();
            const st = (msg.data?.statut || msg.data?.status || '').toUpperCase();
            if (['TERMINEE', 'DONE', 'ECHEC', 'ERROR', 'ANNULEE', 'CANCELLED'].includes(st)) {
              this.refreshState();
            }
          } else if (msg?.event === 'data_updated' || msg?.event === 'schedule_suspended') {
            this.refreshState();
          }
          this.cdr.markForCheck();
        },
        error: () => {
          this.isLiveConnected = false;
          this.cdr.markForCheck();
        }
      });
    } catch {
      this.isLiveConnected = false;
    }
  }

  isRunning(): boolean {
    const s = (this.statusData?.statut || this.statusData?.status || '').toUpperCase();
    return s === 'EN_COURS' || s === 'RUNNING';
  }

  isAnalysisStep(): boolean {
    const step = (this.statusData?.etape || '').toUpperCase();
    return step === 'ANALYSE' || step === 'ENREGISTREMENT' || step === 'TERMINEE';
  }

  getStepState(stepKey: string): 'done' | 'active' | 'pending' {
    const current = (this.statusData?.etape || '').toUpperCase();
    const statut = (this.statusData?.statut || '').toUpperCase();
    const order = this.steps.map(s => s.key);
    const curIdx = order.indexOf(current);
    const targetIdx = order.indexOf(stepKey);

    if (statut === 'TERMINEE') return 'done';
    if (curIdx < 0) return 'pending';
    if (targetIdx < curIdx) return 'done';
    if (targetIdx === curIdx && this.isRunning()) return 'active';
    if (targetIdx === curIdx && statut === 'ECHEC') return 'active';
    return 'pending';
  }

  startIncrementalCollect() {
    this.triggerCollect({ mode: 'INCREMENTAL', eservice: 'e-Concours' });
  }

  startHistoriqueCollect() {
    if (!this.historiqueDepuis || !this.historiquePlafondUsd || this.historiquePlafondUsd <= 0) {
      this.errorMsg = 'La date de début et le plafond de coût (> 0 $) sont obligatoires pour importer l\'historique.';
      return;
    }
    this.triggerCollect({
      mode: 'HISTORIQUE',
      depuis: this.historiqueDepuis,
      plafondUsd: Number(this.historiquePlafondUsd),
      eservice: 'e-Concours'
    });
    this.showHistorique = false;
  }

  private triggerCollect(payload: { mode: string; depuis?: string; plafondUsd?: number; eservice?: string }) {
    this.errorMsg = '';
    this.triggering = true;
    this.cdr.markForCheck();

    this.apiService.triggerScraping(payload).subscribe({
      next: () => {
        this.triggering = false;
        this.elapsedSeconds = 0;
        this.refreshState();
      },
      error: (err) => {
        this.triggering = false;
        this.errorMsg = err?.error?.error || 'Impossible de lancer la collecte.';
        this.cdr.markForCheck();
      }
    });
  }

  cancelCollect() {
    this.apiService.cancelScraping().subscribe({
      next: () => this.refreshState(),
      error: () => this.refreshState()
    });
  }

  estimatedCommentsCapacity(): number {
    const cap = Number(this.historiquePlafondUsd || 0);
    if (cap <= 0.01) return 0;
    return Math.floor((cap - 0.01) / 0.0025);
  }

  parseRejections(raw?: string | Record<string, any> | null): { reason: string; count: number }[] {
    if (!raw) return [];
    try {
      const obj = typeof raw === 'string' ? JSON.parse(raw) : raw;
      if (!obj || typeof obj !== 'object') return [];
      return Object.entries(obj)
        .map(([reason, count]) => ({ reason, count: Number(count) }))
        .filter(item => item.count > 0);
    } catch {
      return [];
    }
  }

  formatDuration(debut?: string | null, fin?: string | null): string {
    if (!debut) return '—';
    const startMs = new Date(debut).getTime();
    const endMs = fin ? new Date(fin).getTime() : Date.now();
    if (isNaN(startMs) || isNaN(endMs) || endMs < startMs) return '—';
    const totalSec = Math.round((endMs - startMs) / 1000);
    if (totalSec < 60) return `${totalSec} s`;
    const min = Math.floor(totalSec / 60);
    const sec = totalSec % 60;
    return `${min} min ${sec < 10 ? '0' : ''}${sec} s`;
  }

  formatElapsedLabel(): string {
    const min = Math.floor(this.elapsedSeconds / 60);
    const sec = this.elapsedSeconds % 60;
    return `${min < 10 ? '0' : ''}${min}:${sec < 10 ? '0' : ''}${sec}`;
  }

  private syncElapsedTimer() {
    if (this.isRunning()) {
      if (this.statusData?.debutLe) {
        const startMs = new Date(this.statusData.debutLe).getTime();
        if (!isNaN(startMs)) {
          this.elapsedSeconds = Math.max(0, Math.floor((Date.now() - startMs) / 1000));
        }
      }
      if (!this.elapsedTimer) {
        this.elapsedTimer = setInterval(() => {
          this.elapsedSeconds++;
          this.cdr.markForCheck();
        }, 1000);
      }
    } else {
      this.stopElapsedTimer();
    }
  }

  private stopElapsedTimer() {
    if (this.elapsedTimer) {
      clearInterval(this.elapsedTimer);
      this.elapsedTimer = null;
    }
  }
}
