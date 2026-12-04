import { Component, OnInit, inject, ChangeDetectorRef, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { RouterModule } from '@angular/router';
import { ApiService } from '../../api.service';
import { AuthService } from '../../auth.service';
import { ThemeService } from '../../theme.service';

@Component({
  selector: 'app-config',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './config.html',
  styleUrls: ['./config.scss']
})
export class ConfigComponent implements OnInit {
  private apiService = inject(ApiService);
  private authService = inject(AuthService);
  public themeService = inject(ThemeService);
  private cdr = inject(ChangeDetectorRef);

  get isDarkMode(): boolean {
    return this.themeService.isDark();
  }

  toggleTheme() {
    this.themeService.toggleTheme();
  }

  showUserMenu = false;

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
  }

  get adminName(): string {
    return this.authService.getUserName() || 'Administrateur';
  }

  configurations: any[] = [];
  sources: any[] = [];
  regles: any[] = [];
  regleFilterPortee: 'ALL' | 'POST' | 'COMMENTAIRE' = 'ALL';

  loading = false;
  saving = false;
  error = '';
  successMsg = '';

  cronPresets: { label: string; value: string }[] = [
    { label: 'Toutes les 6 heures', value: '0 */6 * * *' },
    { label: 'Chaque jour à 02:00 (Recommandé)', value: '0 2 * * *' },
    { label: 'Chaque lundi à 02:00', value: '0 2 * * 1' },
    { label: 'Chaque vendredi à minuit', value: '0 0 * * 5' }
  ];
  selectedCronPreset = '0 2 * * *';

  // Nouvelle source
  newSource = { nom: '', type: 'PAGE', url: '', fournisseur: 'APIFY' };
  sourceBusy = false;

  // Nouvelle règle
  newRegle = { portee: 'POST', action: 'INCLURE', motif: '', estRegex: false, libelle: '' };
  regleBusy = false;

  // Zone « Tester un texte »
  testPortee: 'POST' | 'COMMENTAIRE' = 'COMMENTAIRE';
  testText = '';
  testResult: { retenu: boolean; portee: string; motif: string } | null = null;
  testingText = false;

  ngOnInit() {
    this.loadAll();
  }

  loadAll() {
    this.loadConfigurations();
    this.loadPresets();
    this.loadSources();
    this.loadRegles();
  }

  loadPresets() {
    this.apiService.getSchedulePresets().subscribe({
      next: (list) => {
        if (list && list.length > 0) {
          this.cronPresets = list.map((p: any) => ({
            label: p.recommended ? `${p.label} (Recommandé)` : p.label,
            value: p.cron
          }));
          if (this.configurations.length > 0) {
            const cur = this.configurations[0].expressionCron;
            const match = this.cronPresets.find(p => p.value === cur);
            this.selectedCronPreset = match ? match.value : 'custom';
          }
          this.cdr.markForCheck();
        }
      },
      error: () => {}
    });
  }

  loadConfigurations() {
    this.loading = true;
    this.error = '';
    this.cdr.markForCheck();

    this.apiService.getConfigurations().subscribe({
      next: (data) => {
        this.configurations = data || [];
        if (this.configurations.length > 0) {
          const currentCron = this.configurations[0].expressionCron;
          const match = this.cronPresets.find(p => p.value === currentCron);
          this.selectedCronPreset = match ? match.value : 'custom';
        }
        this.loading = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.error = 'Erreur lors du chargement des configurations.';
        this.loading = false;
        this.cdr.markForCheck();
      }
    });
  }

  loadSources() {
    this.apiService.getSources().subscribe({
      next: (data) => {
        this.sources = data || [];
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  loadRegles() {
    this.apiService.getRegles().subscribe({
      next: (data) => {
        this.regles = data || [];
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  onPresetChange(config: any) {
    if (this.selectedCronPreset !== 'custom') {
      config.expressionCron = this.selectedCronPreset;
    }
  }

  saveConfig(config: any) {
    this.error = '';
    this.successMsg = '';
    this.saving = true;
    this.cdr.markForCheck();

    const payload = {
      expressionCron: config.expressionCron,
      actif: config.actif,
      budgetMensuelUsd: Number(config.budgetMensuelUsd),
      budgetParCollecteUsd: Number(config.budgetParCollecteUsd),
      maxPostsParCollecte: Number(config.maxPostsParCollecte),
      maxCommentairesCollecte: Number(config.maxCommentairesCollecte),
      deltaMinimum: Number(config.deltaMinimum),
      fenetrePostsJours: Number(config.fenetrePostsJours),
      motsCles: config.motsCles,
      urlsCibles: config.urlsCibles
    };

    this.apiService.updateConfiguration(config.id, payload).subscribe({
      next: (updated) => {
        this.configurations[0] = updated;
        this.saving = false;
        this.successMsg = 'Paramètres de planification et budget enregistrés.';
        this.cdr.markForCheck();
        setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 4000);
      },
      error: (err) => {
        this.saving = false;
        this.error = err?.error?.error || 'Erreur lors de l\'enregistrement de la configuration.';
        this.cdr.markForCheck();
      }
    });
  }

  toggleActif(config: any) {
    config.actif = !config.actif;
    this.saveConfig(config);
  }

  budgetUsagePercent(config: any): number {
    const cap = Number(config?.budgetMensuelUsd || 0);
    const spent = Number(config?.budgetConsommeMoisUsd || 0);
    if (cap <= 0) return 0;
    return Math.min(100, Math.round((spent / cap) * 100));
  }

  addSource() {
    if (!this.newSource.nom.trim() || !this.newSource.url.trim()) return;
    this.sourceBusy = true;
    this.error = '';
    this.apiService.createSource(this.newSource).subscribe({
      next: () => {
        this.newSource = { nom: '', type: 'PAGE', url: '', fournisseur: 'APIFY' };
        this.sourceBusy = false;
        this.loadSources();
      },
      error: (err) => {
        this.sourceBusy = false;
        this.error = err?.error?.error || 'Impossible d\'ajouter la source.';
        this.cdr.markForCheck();
      }
    });
  }

  toggleSource(src: any) {
    this.apiService.updateSource(src.id, { actif: !src.actif }).subscribe({
      next: (updated) => {
        src.actif = updated.actif;
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  removeSource(src: any) {
    this.apiService.deleteSource(src.id).subscribe({
      next: () => this.loadSources(),
      error: () => {}
    });
  }

  filteredRegles(): any[] {
    if (this.regleFilterPortee === 'ALL') return this.regles;
    return this.regles.filter(r => r.portee === this.regleFilterPortee);
  }

  addRegle() {
    if (!this.newRegle.motif.trim() || !this.newRegle.libelle.trim()) return;
    this.regleBusy = true;
    this.error = '';
    this.apiService.createRegle(this.newRegle).subscribe({
      next: () => {
        this.newRegle = { portee: 'POST', action: 'INCLURE', motif: '', estRegex: false, libelle: '' };
        this.regleBusy = false;
        this.loadRegles();
      },
      error: (err) => {
        this.regleBusy = false;
        this.error = err?.error?.error || 'Impossible d\'ajouter la règle.';
        this.cdr.markForCheck();
      }
    });
  }

  toggleRegle(regle: any) {
    this.apiService.updateRegle(regle.id, { actif: !regle.actif }).subscribe({
      next: (updated) => {
        regle.actif = updated.actif;
        this.cdr.markForCheck();
      },
      error: () => {}
    });
  }

  removeRegle(regle: any) {
    this.apiService.deleteRegle(regle.id).subscribe({
      next: () => this.loadRegles(),
      error: () => {}
    });
  }

  runTextTest() {
    if (!this.testText.trim()) return;
    this.testingText = true;
    this.testResult = null;
    this.apiService.testRegleTexte(this.testPortee, this.testText).subscribe({
      next: (res) => {
        this.testResult = res;
        this.testingText = false;
        this.cdr.markForCheck();
      },
      error: () => {
        this.testingText = false;
        this.cdr.markForCheck();
      }
    });
  }
}
