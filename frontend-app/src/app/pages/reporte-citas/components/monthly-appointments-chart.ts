import { Component, Input, OnChanges } from '@angular/core';
import { ReporteCitasPorMedico } from '../../../shared/models/reporte-citas.model';

interface ChartBar {
  key: string;
  month: number;
  monthLabel: string;
  professional: string;
  count: number;
  color: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

interface ChartAxisTick {
  value: number;
  y: number;
}

interface ChartMonthTick {
  label: string;
  x: number;
}

@Component({
  selector: 'app-monthly-appointments-chart',
  styleUrl: './monthly-appointments-chart.scss',
  templateUrl: './monthly-appointments-chart.html',
})
export class MonthlyAppointmentsChart implements OnChanges {
  @Input({ required: true }) report!: ReporteCitasPorMedico;

  readonly chartHeight = 340;
  readonly chartLeft = 58;
  readonly chartRight = 20;
  readonly chartTop = 18;
  readonly chartBottom = 42;
  readonly plotHeight = this.chartHeight - this.chartTop - this.chartBottom;
  bars: ChartBar[] = [];
  axisTicks: ChartAxisTick[] = [];
  monthTicks: ChartMonthTick[] = [];
  svgWidth = 960;

  private readonly colors = [
    '#0b8582',
    '#3c7890',
    '#c47a3d',
    '#735da7',
    '#c65363',
    '#4d8b63',
    '#4773a8',
    '#9a6a8a',
  ];

  ngOnChanges(): void {
    this.svgWidth = this.calculateWidth();
    this.bars = this.buildBars();
    this.axisTicks = this.buildAxisTicks();
    this.monthTicks = this.buildMonthTicks();
  }

  professionalColor(index: number): string {
    return this.colors[index % this.colors.length];
  }

  private calculateWidth(): number {
    const professionalCount = Math.max(1, this.report.profesionales.length);
    const monthCount = Math.max(1, this.report.meses.length);
    const groupWidth = Math.max(66, professionalCount * 14 + 12);
    return Math.max(
      960,
      this.chartLeft + this.chartRight + monthCount * groupWidth,
    );
  }

  private buildBars(): ChartBar[] {
    const monthCount = Math.max(1, this.report.meses.length);
    const professionalCount = Math.max(1, this.report.profesionales.length);
    const plotWidth = this.svgWidth - this.chartLeft - this.chartRight;
    const groupWidth = plotWidth / monthCount;
    const barWidth = Math.max(2, Math.min(14, (groupWidth - 8) / professionalCount));
    const counts = new Map<string, number>();

    for (const result of this.report.resultados) {
      const key = `${result.mes}:${result.medico_id}`;
      counts.set(key, (counts.get(key) ?? 0) + result.cantidad);
    }

    const rawMaxCount = Math.max(0, ...counts.values());
    const step = Math.max(1, Math.ceil(rawMaxCount / 4));
    const scaleMax = step * 4;
    const plotBottom = this.chartTop + this.plotHeight;

    return this.report.meses.flatMap((month, monthIndex) => {
      const groupStart = this.chartLeft + monthIndex * groupWidth;
      const barsWidth = barWidth * this.report.profesionales.length;
      const barsStart = groupStart + (groupWidth - barsWidth) / 2;

      return this.report.profesionales.map((professional, professionalIndex) => {
        const count = counts.get(`${month}:${professional.medico_id}`) ?? 0;
        const height = count / scaleMax * this.plotHeight;

        return {
          key: `${month}:${professional.medico_id}`,
          month,
          monthLabel: this.monthName(month),
          professional: professional.medico,
          count,
          color: this.professionalColor(professionalIndex),
          x: barsStart + professionalIndex * barWidth,
          y: plotBottom - height,
          width: barWidth,
          height,
        };
      });
    });
  }

  private buildAxisTicks(): ChartAxisTick[] {
    const maxCount = Math.max(0, ...this.bars.map((bar) => bar.count));
    const step = Math.max(1, Math.ceil(maxCount / 4));
    const scaleMax = step * 4;
    const plotBottom = this.chartTop + this.plotHeight;

    return Array.from({ length: 5 }, (_, index) => {
      const value = index * step;
      return {
        value,
        y: plotBottom - value / scaleMax * this.plotHeight,
      };
    });
  }

  private buildMonthTicks(): ChartMonthTick[] {
    const plotWidth = this.svgWidth - this.chartLeft - this.chartRight;
    const groupWidth = plotWidth / Math.max(1, this.report.meses.length);

    return this.report.meses.map((month, index) => ({
      label: this.monthShortName(month),
      x: this.chartLeft + index * groupWidth + groupWidth / 2,
    }));
  }

  private monthName(month: number): string {
    return this.monthNames[month - 1] ?? `Mes ${month}`;
  }

  private monthShortName(month: number): string {
    return this.monthShortNames[month - 1] ?? `${month}`;
  }

  private readonly monthNames = [
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio',
    'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre',
  ];
  private readonly monthShortNames = [
    'Ene', 'Feb', 'Mar', 'Abr', 'May', 'Jun',
    'Jul', 'Ago', 'Sep', 'Oct', 'Nov', 'Dic',
  ];
}
