import { HttpErrorResponse } from '@angular/common/http';
import { isPlatformBrowser } from '@angular/common';
import { ChangeDetectorRef, Component, PLATFORM_ID, inject } from '@angular/core';
import { Auth } from '../../core/services/auth';
import { ReportesService } from '../../core/services/reportes.service';
import { SearchableSelectOption } from '../../shared/components/searchable-select/searchable-select';
import { ReporteCitasPorMedico } from '../../shared/models/reporte-citas.model';
import { ReportFilters } from './components/report-filters';
import { MonthlyAppointmentsChart } from './components/monthly-appointments-chart';
import { ReportDetailsTable } from './components/report-details-table';

@Component({
  imports: [ReportFilters, MonthlyAppointmentsChart, ReportDetailsTable],
  selector: 'app-reporte-citas',
  styleUrl: './reporte-citas.scss',
  templateUrl: './reporte-citas.html',
})
export class ReporteCitas {
  private readonly auth = inject(Auth);
  private readonly reportesService = inject(ReportesService);
  private readonly changeDetector = inject(ChangeDetectorRef);
  private readonly platformId = inject(PLATFORM_ID);
  private requestSequence = 0;

  readonly currentYear = new Date().getFullYear();
  selectedYear: number | null = this.currentYear;
  selectedProfessional = '';
  professionals: ReporteCitasPorMedico['profesionales'] = [];
  report: ReporteCitasPorMedico | null = null;
  isLoading = false;
  error = '';
  yearError = '';

  get canFilterByProfessional(): boolean {
    return this.auth.roles().some((role) => ['AGENDADOR', 'AUDITOR'].includes(role));
  }

  get professionalOptions(): SearchableSelectOption[] {
    return [
      { value: '', label: 'Todos los profesionales' },
      ...this.professionals.map((professional) => ({
        value: professional.medico_id.toString(),
        label: professional.medico,
        searchText: professional.medico,
        detail: professional.tipo_profesional === 'TERAPISTA'
          ? 'Terapista'
          : 'Médico',
      })),
    ];
  }

  get selectedProfessionalLabel(): string {
    if (!this.selectedProfessional) return 'Todos los profesionales';
    return this.professionals.find(
      (professional) => professional.medico_id === Number(this.selectedProfessional),
    )?.medico ?? 'Profesional seleccionado';
  }

  ngOnInit(): void {
    if (!isPlatformBrowser(this.platformId)) return;
    this.loadReport();
  }

  onYearChange(year: number | null): void {
    this.selectedYear = year;
    this.yearError = '';

    if (year === null || !Number.isInteger(year) || year < 1) {
      this.invalidateReport('Ingresa un año válido.');
      return;
    }

    if (year > this.currentYear) {
      this.invalidateReport('El año debe ser el actual o uno anterior.');
      return;
    }

    this.loadReport();
  }

  onProfessionalChange(professionalId: string): void {
    if (!this.canFilterByProfessional) return;
    this.selectedProfessional = professionalId;
    this.loadReport();
  }

  private loadReport(): void {
    const anio = this.selectedYear;
    if (anio === null) return;

    const requestId = ++this.requestSequence;
    const medicoId = this.canFilterByProfessional && this.selectedProfessional
      ? Number(this.selectedProfessional)
      : undefined;
    this.isLoading = true;
    this.error = '';
    this.report = null;

    this.reportesService.getCitasPorMedico(anio, medicoId).subscribe({
      next: (report) => {
        if (requestId !== this.requestSequence) return;
        this.report = report;
        if (!this.selectedProfessional) {
          this.professionals = report.profesionales;
        }
        this.isLoading = false;
        this.changeDetector.markForCheck();
      },
      error: (error: unknown) => {
        if (requestId !== this.requestSequence) return;
        this.error = this.errorMessage(error);
        this.isLoading = false;
        this.changeDetector.markForCheck();
      },
    });
  }

  private invalidateReport(message: string): void {
    this.requestSequence += 1;
    this.isLoading = false;
    this.report = null;
    this.error = '';
    this.yearError = message;
  }

  private errorMessage(error: unknown): string {
    const response = error instanceof HttpErrorResponse ? error.error : error;
    if (typeof response === 'string') return response;
    if (response && typeof response === 'object' && 'detail' in response) {
      const detail = response.detail;
      if (typeof detail === 'string') return detail;
      if (Array.isArray(detail)) return detail.join(' ');
    }
    return 'No fue posible cargar el reporte de citas. Intenta nuevamente.';
  }
}
