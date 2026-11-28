import { Component, Input, OnChanges } from '@angular/core';
import {
  EstadoCitaReporte,
  ReporteCitasPorMedico,
} from '../../../shared/models/reporte-citas.model';

interface ReportStateCount {
  codigo: EstadoCitaReporte;
  nombre: string;
  cantidad: number;
}

interface ReportDetailsRow {
  key: string;
  mes: string;
  profesional: string;
  tipoProfesional: string;
  estados: ReportStateCount[];
  total: number;
}

@Component({
  selector: 'app-report-details-table',
  styleUrl: './report-details-table.scss',
  templateUrl: './report-details-table.html',
})
export class ReportDetailsTable implements OnChanges {
  @Input({ required: true }) report!: ReporteCitasPorMedico;

  rows: ReportDetailsRow[] = [];
  stateTotals: ReportStateCount[] = [];

  private readonly monthNames = [
    'Enero', 'Febrero', 'Marzo', 'Abril', 'Mayo', 'Junio',
    'Julio', 'Agosto', 'Septiembre', 'Octubre', 'Noviembre', 'Diciembre',
  ];

  ngOnChanges(): void {
    const counts = new Map<string, number>();
    for (const result of this.report.resultados) {
      counts.set(
        `${result.medico_id}:${result.mes}:${result.estado}`,
        result.cantidad,
      );
    }

    this.rows = this.report.profesionales.flatMap((professional) =>
      this.report.meses.map((month) => {
        const states = this.report.estados.map((state) => ({
          codigo: state.codigo,
          nombre: state.nombre,
          cantidad: counts.get(
            `${professional.medico_id}:${month}:${state.codigo}`,
          ) ?? 0,
        }));

        return {
          key: `${professional.medico_id}:${month}`,
          mes: this.monthNames[month - 1] ?? `Mes ${month}`,
          profesional: professional.medico,
          tipoProfesional: professional.tipo_profesional === 'TERAPISTA'
            ? 'Terapista'
            : 'Médico',
          estados: states,
          total: states.reduce((total, state) => total + state.cantidad, 0),
        };
      }),
    );

    this.stateTotals = this.report.estados.map((state) => ({
      codigo: state.codigo,
      nombre: state.nombre,
      cantidad: this.report.resultados
        .filter((result) => result.estado === state.codigo)
        .reduce((total, result) => total + result.cantidad, 0),
    }));
  }
}
