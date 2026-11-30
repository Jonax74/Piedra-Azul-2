import { inject, Injectable } from '@angular/core';
import { timeout } from 'rxjs';
import { ReporteCitasPorMedico } from '../../shared/models/reporte-citas.model';
import { ApiService } from './api.service';

@Injectable({ providedIn: 'root' })
export class ReportesService {
  private readonly api = inject(ApiService);

  getCitasPorMedico(anio: number, medicoId?: number) {
    return this.api.get<ReporteCitasPorMedico>(
      '/reportes/citas/por-medico/',
      { anio, medico: medicoId },
    ).pipe(timeout({ first: 12000 }));
  }
}
