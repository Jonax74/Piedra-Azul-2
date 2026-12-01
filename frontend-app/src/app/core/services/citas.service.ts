import { Injectable } from '@angular/core';
import { ApiService } from './api.service';
import { inject } from '@angular/core';
import { Cita } from '../../shared/models/cita.model';
import { timeout } from 'rxjs';

interface AgendaResponse {
  cantidad: number;
  resultados: Cita[];
}

export type SeccionAgenda = 'agenda' | 'historial';

interface AgendaDatesResponse {
  mes: string;
  fechas: string[];
}

interface AvailableDatesResponse {
  medico: number;
  mes: string;
  fechas: string[];
}

export interface HistorialPacienteResponse {
  paciente: {
    nombre: string;
    cedula: number;
    fecha_nacimiento: string;
    genero: string;
    telefono: string;
    correo: string | null;
  };
  cantidad: number;
  citas: Array<{
    id: number;
    fecha_hora: string;
    medico: string;
    tipo_profesional: string;
    estado: string;
  }>;
}

interface FranjasResponse {
  medico: number;
  fecha: string;
  cantidad: number;
  franjas: Array<{
    fecha: string;
    hora: string;
    fecha_hora: string;
  }>;
}

@Injectable({ providedIn: 'root' })
export class CitasService {
  private readonly api = inject(ApiService);

  getAgenda(medicoId?: number, fecha?: string, seccion: SeccionAgenda = 'agenda') {
    return this.api.get<AgendaResponse>('/citas/agenda/', {
      medico: medicoId,
      fecha,
      seccion,
    }).pipe(timeout({ first: 12000 }));
  }

  getHistorialPaciente(cedula: string) {
    return this.api.get<HistorialPacienteResponse>('/citas/agenda/paciente/', { cedula })
      .pipe(timeout({ first: 12000 }));
  }

  getFechasAgenda(mes: string, medicoId?: number, seccion: SeccionAgenda = 'agenda') {
    return this.api.get<AgendaDatesResponse>('/citas/agenda/fechas/', {
      mes,
      medico: medicoId,
      seccion,
    }).pipe(timeout({ first: 12000 }));
  }

  exportarAgenda(medicoId: number, fecha: string, seccion: SeccionAgenda = 'agenda') {
    return this.api.getBlob('/citas/agenda/exportar/', {
      medico: medicoId,
      fecha,
      seccion,
    }).pipe(timeout({ first: 12000 }));
  }

  exportarAgendaMedico(fecha: string, seccion: SeccionAgenda = 'agenda') {
    return this.api.getBlob('/citas/medico/agenda/exportar/', { fecha, seccion })
      .pipe(timeout({ first: 12000 }));
  }

  getAgendaMedico(fecha?: string, seccion: SeccionAgenda = 'agenda') {
    return this.api.get<AgendaResponse>('/citas/medico/agenda/', {
      fecha,
      seccion,
    }).pipe(timeout({ first: 12000 }));
  }

  getFranjasDisponibles(medicoId: number, fecha: string) {
    return this.api.get<FranjasResponse>('/citas/disponibles/', { medico: medicoId, fecha }).pipe(timeout({ first: 12000 }));
  }

  getFechasDisponibles(medicoId: number, mes: string) {
    return this.api.get<AvailableDatesResponse>('/citas/disponibles/fechas/', {
      medico: medicoId,
      mes,
    }).pipe(timeout({ first: 12000 }));
  }

  getCitas() {
    return this.api.get<Cita[]>('/citas/');
  }

  crearCita(payload: Partial<Cita>) {
    return this.api.post<Cita>('/citas/', payload);
  }

  actualizarCita(id: number, payload: Partial<Cita>) {
    return this.api.put<Cita>(`/citas/${id}/`, payload);
  }

  actualizarEstadoCita(
    id: number,
    payload: Pick<Cita, 'estado'>
      & Partial<Pick<Cita, 'fecha_hora' | 'motivo_cancelacion' | 'tipo_motivo_cancelacion'>>,
  ) {
    return this.api.patch<Cita>(`/citas/${id}/`, payload);
  }
}
