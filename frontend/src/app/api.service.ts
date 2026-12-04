import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable } from 'rxjs';

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private baseUrl = 'http://localhost:8080/api';

  constructor(private http: HttpClient) { }

  getStats(): Observable<any> {
    return this.http.get(`${this.baseUrl}/stats`);
  }

  getStatsByService(): Observable<any> {
    return this.http.get(`${this.baseUrl}/stats/by-service`);
  }

  getCausesStats(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/stats/causes`);
  }

  // Flux temps réel Server-Sent Events (SSE)
  getServerSentEvents(): Observable<any> {
    return new Observable(observer => {
      const eventSource = new EventSource(`${this.baseUrl}/stream/events`);
      const events = ['init', 'data_updated', 'scrape_status', 'schedule_suspended'];

      for (const evt of events) {
        eventSource.addEventListener(evt, (event: any) => {
          try {
            observer.next({ event: evt, data: JSON.parse(event.data) });
          } catch {
            observer.next({ event: evt, data: event.data });
          }
        });
      }

      eventSource.onerror = (error) => {
        observer.error(error);
      };

      return () => {
        eventSource.close();
      };
    });
  }

  getWordCloudData(service: string = 'ALL', polarite: string = 'NEGATIF'): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/stats/wordcloud?service=${service}&polarite=${polarite}`);
  }

  // --- Authentification ---
  login(email: string, password: string): Observable<any> {
    return this.http.post(`http://localhost:8080/api/auth/login`, { email, password });
  }

  getRecentPublications(page: number = 0, size: number = 20, service: string = 'ALL', sentiment: string = 'ALL', period: string = 'ALL'): Observable<any> {
    return this.http.get<any>(`${this.baseUrl}/publications/recent?page=${page}&size=${size}&service=${service}&sentiment=${sentiment}&period=${period}`);
  }

  // Analyse manuelle d'un commentaire via l'IA
  analyzeText(text: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/analyze`, { text });
  }

  // Exporter les données en CSV avec filtres
  exportCSV(service: string, period: string, sentiment: string = 'ALL', dateDebut?: string, dateFin?: string): Observable<Blob> {
    let url = `${this.baseUrl}/dashboard/export?service=${service}&period=${period}&sentiment=${sentiment}`;
    if (dateDebut) url += `&dateDebut=${dateDebut}`;
    if (dateFin)   url += `&dateFin=${dateFin}`;
    return this.http.get(url, { responseType: 'blob' });
  }

  // Corrigé (Phase 5) : route backend réelle /api/export/annotation
  exportForAnnotation(): Observable<Blob> {
    return this.http.get(`${this.baseUrl}/export/annotation`, { responseType: 'blob' });
  }

  // --- Collecte v2 ---
  triggerScraping(params: { mode?: string; depuis?: string; plafondUsd?: number; eservice?: string }): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/trigger`, params || { mode: 'INCREMENTAL' });
  }

  cancelScraping(): Observable<any> {
    return this.http.delete(`${this.baseUrl}/scrape/cancel`);
  }

  getScrapeStatus(): Observable<any> {
    return this.http.get(`${this.baseUrl}/scrape/status`);
  }

  getScrapeJobs(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/scrape/jobs`);
  }

  getScrapeLogs(): Observable<any> {
    return this.http.get(`${this.baseUrl}/scrape/logs`);
  }

  resetData(): Observable<any> {
    return this.http.delete(`${this.baseUrl}/scrape/reset`);
  }

  triggerScrapeImport(csvPath?: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/import`, csvPath ? { csvPath } : {});
  }

  importCorpus(): Observable<any> {
    return this.http.post(`${this.baseUrl}/scrape/import-corpus`, {});
  }

  // --- Gestion des Utilisateurs (Admin) ---
  getUsers(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/utilisateurs`);
  }

  createUser(user: any): Observable<any> {
    return this.http.post(`${this.baseUrl}/admin/utilisateurs`, user);
  }

  updateUser(id: number, user: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/utilisateurs/${id}`, user);
  }

  deleteUser(id: number): Observable<any> {
    return this.http.delete(`${this.baseUrl}/admin/utilisateurs/${id}`);
  }

  changePassword(id: number, motDePasse: string): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/utilisateurs/${id}/password`, { motDePasse });
  }

  // --- Configuration, Presets, Sources & Règles (Admin) ---
  getConfigurations(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/config`);
  }

  updateConfiguration(id: number, config: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/config/${id}`, config);
  }

  getSchedulePresets(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/config/presets`);
  }

  getSources(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/sources`);
  }

  createSource(source: any): Observable<any> {
    return this.http.post(`${this.baseUrl}/admin/sources`, source);
  }

  updateSource(id: number, source: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/sources/${id}`, source);
  }

  deleteSource(id: number): Observable<any> {
    return this.http.delete(`${this.baseUrl}/admin/sources/${id}`);
  }

  getRegles(): Observable<any[]> {
    return this.http.get<any[]>(`${this.baseUrl}/admin/regles`);
  }

  createRegle(regle: any): Observable<any> {
    return this.http.post(`${this.baseUrl}/admin/regles`, regle);
  }

  updateRegle(id: number, regle: any): Observable<any> {
    return this.http.put(`${this.baseUrl}/admin/regles/${id}`, regle);
  }

  deleteRegle(id: number): Observable<any> {
    return this.http.delete(`${this.baseUrl}/admin/regles/${id}`);
  }

  testRegleTexte(portee: string, text: string): Observable<any> {
    return this.http.post(`${this.baseUrl}/admin/regles/test`, { portee, text });
  }
}
