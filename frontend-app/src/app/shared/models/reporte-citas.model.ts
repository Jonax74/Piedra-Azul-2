export type EstadoCitaReporte =
  | 'PROGRAMADA'
  | 'CONFIRMADA'
  | 'REAGENDADA'
  | 'ATENDIDA'
  | 'NO_ASISTIDA'
  | 'CANCELADA';

export interface EstadoReporteCitas {
  codigo: EstadoCitaReporte;
  nombre: string;
}

export interface ProfesionalReporteCitas {
  medico_id: number;
  medico: string;
  tipo_profesional: 'MEDICO' | 'TERAPISTA';
}

export interface ResultadoReporteCitas {
  anio: number;
  mes: number;
  medico_id: number;
  medico: string;
  tipo_profesional: 'MEDICO' | 'TERAPISTA';
  estado: EstadoCitaReporte;
  cantidad: number;
}

export interface ReporteCitasPorMedico {
  anio: number;
  meses: number[];
  estados: EstadoReporteCitas[];
  profesionales: ProfesionalReporteCitas[];
  cantidad_total: number;
  resultados: ResultadoReporteCitas[];
}
