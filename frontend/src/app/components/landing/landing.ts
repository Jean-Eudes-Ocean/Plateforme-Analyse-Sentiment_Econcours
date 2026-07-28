import { Component } from '@angular/core';
import { Router } from '@angular/router';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-landing',
  standalone: true,
  imports: [CommonModule],
  templateUrl: './landing.html',
  styleUrls: ['./landing.scss']
})
export class LandingComponent {

  constructor(private router: Router) { }

  goToLogin() {
    this.router.navigate(['/login']);
  }

  features = [
    {
      icon: 'M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z',
      title: 'Tableaux de Bord Analytiques',
      desc: 'Visualisez en temps réel les sentiments des citoyens sur tous les e-services gouvernementaux via des graphiques interactifs.'
    },
    {
      icon: 'M9.663 17h4.673M12 3v1m6.364 1.636l-.707.707M21 12h-1M4 12H3m3.343-5.657l-.707-.707m2.828 9.9a5 5 0 117.072 0l-.548.547A3.374 3.374 0 0014 18.469V19a2 2 0 11-4 0v-.531c0-.895-.356-1.754-.988-2.386l-.548-.547z',
      title: 'Intelligence Artificielle NLP',
      desc: 'Analyse automatique des avis citoyens par traitement du langage naturel pour une classification précise des sentiments.'
    },
    {
      icon: 'M8 10h.01M12 10h.01M16 10h.01M9 16H5a2 2 0 01-2-2V6a2 2 0 012-2h14a2 2 0 012 2v8a2 2 0 01-2 2h-5l-5 5v-5z',
      title: 'Collecte Multi-Plateformes',
      desc: 'Agrégation automatique des commentaires depuis Facebook, Twitter et autres réseaux sociaux liés aux e-services.'
    },
    {
      icon: 'M9 17v-2m3 2v-4m3 4v-6m2 10H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z',
      title: 'Rapports & Exports CSV',
      desc: 'Générez des rapports détaillés filtrés par service, période et sentiment pour alimenter vos prises de décisions.'
    },
    {
      icon: 'M13 7h8m0 0v8m0-8l-8 8-4-4-6 6',
      title: 'Évolution Temporelle',
      desc: "Suivez les tendances des sentiments dans le temps pour anticiper les problèmes et mesurer l'impact des actions correctives."
    },
    {
      icon: 'M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z',
      title: 'Accès Sécurisé & Rôles',
      desc: 'Gestion des accès par rôle (Décideur / Admin) avec authentification sécurisée pour protéger les données sensibles.'
    }
  ];

  stats = [
    { value: '1', label: 'Plateforme e-Concours' },
    { value: '4', label: 'Types de Sentiments' },
    { value: '100%', label: 'Automatisé par IA' },
    { value: '24/7', label: 'Disponibilité' }
  ];

  barHeights = [65, 80, 55, 90, 70, 85, 60, 95, 75, 88, 65, 92];
}
