import { Component, EventEmitter, Input, Output } from '@angular/core';
import { FormsModule } from '@angular/forms';
import {
  SearchableSelect,
  SearchableSelectOption,
} from '../../../shared/components/searchable-select/searchable-select';

@Component({
  imports: [FormsModule, SearchableSelect],
  selector: 'app-report-filters',
  styleUrl: './report-filters.scss',
  templateUrl: './report-filters.html',
})
export class ReportFilters {
  @Input() currentYear = new Date().getFullYear();
  @Input() selectedYear: number | null = this.currentYear;
  @Input() showProfessionalFilter = false;
  @Input() selectedProfessional = '';
  @Input() professionalOptions: SearchableSelectOption[] = [];

  @Output() readonly yearChange = new EventEmitter<number | null>();
  @Output() readonly professionalChange = new EventEmitter<string>();
}
