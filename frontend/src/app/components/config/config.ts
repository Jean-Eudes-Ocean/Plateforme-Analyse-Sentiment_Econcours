import { Component, OnInit, inject, ChangeDetectorRef } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ApiService } from '../../api.service';

@Component({
  selector: 'app-config',
  standalone: true,
  imports: [CommonModule, FormsModule],
  templateUrl: './config.html',
  styleUrls: ['./config.scss']
})
export class ConfigComponent implements OnInit {
  private apiService = inject(ApiService);
  private cdr = inject(ChangeDetectorRef);

  configurations: any[] = [];
  loading = false;
  error = '';
  successMsg = '';

  ngOnInit() {
    this.loadConfigurations();
  }

  loadConfigurations() {
    this.loading = true;
    this.error = '';
    this.cdr.markForCheck();

    this.apiService.getConfigurations().subscribe({
      next: (data) => {
        this.configurations = data;
        this.loading = false;
        this.cdr.markForCheck();
      },
      error: (err) => {
        this.error = 'Erreur lors du chargement des configurations.';
        this.loading = false;
        this.cdr.markForCheck();
      }
    });
  }

  saveConfig(config: any) {
    this.error = '';
    this.successMsg = '';
    this.apiService.updateConfiguration(config.id, config).subscribe({
      next: (updatedConfig) => {
        this.successMsg = `Configuration pour ${config.nomService} enregistrée avec succès.`;
        this.cdr.markForCheck();
        setTimeout(() => { this.successMsg = ''; this.cdr.markForCheck(); }, 3000);
      },
      error: () => {
        this.error = `Erreur lors de l'enregistrement de la configuration pour ${config.nomService}.`;
        this.cdr.markForCheck();
      }
    });
  }

  toggleActif(config: any) {
    config.actif = !config.actif;
    this.saveConfig(config);
  }
}
