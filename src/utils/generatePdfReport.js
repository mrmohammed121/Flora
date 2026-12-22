import { jsPDF } from 'jspdf';
import autoTable from 'jspdf-autotable';

function getBase64Image(url) {
  return new Promise((resolve) => {
    if (!url) return resolve(null);
    if (typeof url === 'string' && url.startsWith('data:image/')) {
      return resolve(url);
    }
    const img = new Image();
    img.crossOrigin = 'Anonymous';
    img.onload = () => {
      try {
        const canvas = document.createElement('canvas');
        canvas.width = img.naturalWidth || img.width || 400;
        canvas.height = img.naturalHeight || img.height || 400;
        canvas.getContext('2d').drawImage(img, 0, 0);
        resolve(canvas.toDataURL('image/jpeg', 0.85));
      } catch {
        resolve(null);
      }
    };
    img.onerror = () => resolve(null);
    img.src = url;
  });
}

/**
 * Generates a comprehensive, paginated A4 FloraScan AI Agricultural Pathology Report.
 * Uses real OpenCV backend overlays (never simulated ellipses), keeps severity separate
 * from AI confidence, and preserves calculator + retrieved center data when present.
 */
export async function generatePdfReport(diagnosisData, previewUrl, options = {}) {
  if (!diagnosisData) {
    throw new Error('No scan data available to export');
  }

  const doc = new jsPDF({ orientation: 'portrait', unit: 'mm', format: 'a4' });
  const pageWidth = doc.internal.pageSize.getWidth();
  const pageHeight = doc.internal.pageSize.getHeight();
  const margin = 14;
  const contentWidth = pageWidth - margin * 2;
  const bottomLimit = pageHeight - 18;

  const reportId = diagnosisData.report_id || options.scanId || `FS-${Date.now().toString().slice(-7)}`;
  const dateStr = diagnosisData.analysis_timestamp
    ? new Date(diagnosisData.analysis_timestamp).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
    : (options.timestamp || new Date().toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' }));
  const statusLabel = diagnosisData.status_display || diagnosisData.status || 'Assessed';

  let currentY = 35;

  const drawHeaderAndFooter = (pageNo) => {
    if (pageNo === 1) {
      doc.setFillColor(6, 95, 70);
      doc.rect(0, 0, pageWidth, 28, 'F');
      doc.setFillColor(16, 185, 129);
      doc.rect(0, 28, pageWidth, 1.5, 'F');
      doc.setTextColor(255, 255, 255);
      doc.setFont('helvetica', 'bold');
      doc.setFontSize(15);
      doc.text('FloraScan AI — Plant Disease & Agronomy Report', margin, 12);
      doc.setFont('helvetica', 'normal');
      doc.setFontSize(8.5);
      doc.text(`Status: ${statusLabel}`, margin, 19);
      doc.text(`Report ID: ${reportId}`, pageWidth - margin, 12, { align: 'right' });
      doc.text(`Generated: ${dateStr}`, pageWidth - margin, 19, { align: 'right' });
    }
    doc.setDrawColor(226, 232, 240);
    doc.line(margin, pageHeight - 12, pageWidth - margin, pageHeight - 12);
    doc.setFontSize(7);
    doc.setTextColor(120, 130, 145);
    doc.text('FloraScan AI • Decision-Support Screening Report (Not a Lab Diagnosis)', margin, pageHeight - 7);
    doc.text(`Report ${reportId} • Page ${pageNo}`, pageWidth - margin, pageHeight - 7, { align: 'right' });
  };

  let pageCount = 1;
  drawHeaderAndFooter(pageCount);

  const ensureSpace = (neededMm) => {
    if (currentY + neededMm > bottomLimit) {
      doc.addPage();
      pageCount += 1;
      drawHeaderAndFooter(pageCount);
      currentY = 16;
    }
  };

  const addSectionTitle = (title) => {
    ensureSpace(16);
    doc.setFontSize(10.5);
    doc.setFont('helvetica', 'bold');
    doc.setTextColor(6, 95, 70);
    doc.text(title, margin, currentY);
    currentY += 4;
  };

  const addWrappedBlock = (label, text) => {
    const val = text && String(text).trim() ? String(text).trim() : 'Not available / Requires verification';
    const lines = doc.splitTextToSize(label ? `${label}: ${val}` : val, contentWidth - 4);
    const height = lines.length * 4.2 + 2;
    ensureSpace(height);
    doc.setFontSize(8.5);
    doc.setFont('helvetica', 'normal');
    doc.setTextColor(30, 41, 59);
    doc.text(lines, margin + 2, currentY);
    currentY += height;
  };

  // 1. SPECIMEN IMAGES & PLANT IDENTIFICATION SUMMARY
  const baseImgData = await getBase64Image(previewUrl);
  const rawOverlay = diagnosisData.contour_overlay
    ? (diagnosisData.contour_overlay.startsWith('data:')
        ? diagnosisData.contour_overlay
        : `data:image/jpeg;base64,${diagnosisData.contour_overlay}`)
    : (diagnosisData.images?.lesion_mask || null);
  const realOverlayData = rawOverlay ? await getBase64Image(rawOverlay) : null;

  ensureSpace(56);
  const boxW = 48;
  const boxH = 40;
  if (baseImgData) {
    doc.setDrawColor(203, 213, 225);
    doc.setFillColor(248, 250, 252);
    doc.roundedRect(margin, currentY, boxW, boxH + 7, 2, 2, 'FD');
    try { doc.addImage(baseImgData, 'JPEG', margin + 2, currentY + 2, boxW - 4, boxH - 4); } catch {}
    doc.setFontSize(7.5);
    doc.setTextColor(51, 65, 85);
    doc.text('Uploaded Specimen', margin + boxW / 2, currentY + boxH + 4, { align: 'center' });
  }

  const ovX = baseImgData ? margin + boxW + 6 : margin;
  doc.setDrawColor(203, 213, 225);
  doc.setFillColor(248, 250, 252);
  doc.roundedRect(ovX, currentY, boxW, boxH + 7, 2, 2, 'FD');
  if (realOverlayData) {
    try { doc.addImage(realOverlayData, 'JPEG', ovX + 2, currentY + 2, boxW - 4, boxH - 4); } catch {}
    doc.setFontSize(7.5);
    doc.text('OpenCV Segmentation', ovX + boxW / 2, currentY + boxH + 4, { align: 'center' });
  } else {
    doc.setFontSize(7.5);
    doc.setTextColor(100, 116, 139);
    doc.text('Segmentation overlay', ovX + boxW / 2, currentY + 19, { align: 'center' });
    doc.text('not available', ovX + boxW / 2, currentY + 24, { align: 'center' });
  }

  const infoX = ovX + boxW + 6;
  const infoW = pageWidth - margin - infoX;
  doc.setFillColor(240, 253, 244);
  doc.setDrawColor(187, 247, 208);
  doc.roundedRect(infoX, currentY, infoW, boxH + 7, 2, 2, 'FD');
  doc.setFont('helvetica', 'bold');
  doc.setFontSize(8);
  doc.setTextColor(21, 128, 61);
  doc.text('1. PLANT & DISEASE OVERVIEW', infoX + 3, currentY + 6);
  doc.setTextColor(15, 23, 42);
  doc.setFontSize(9.5);
  doc.text(`Plant: ${diagnosisData.crop || 'Unknown'}`, infoX + 3, currentY + 13);
  doc.setFont('helvetica', 'normal');
  doc.setFontSize(8);
  doc.text(`Scientific: ${diagnosisData.scientific_name || 'Unconfirmed'}`, infoX + 3, currentY + 19);
  doc.text(`Family: ${diagnosisData.plant_family || 'Not available'}`, infoX + 3, currentY + 24);
  doc.text(`Disease: ${diagnosisData.diagnosis_performed ? diagnosisData.disease : 'Requires verification'}`, infoX + 3, currentY + 30);
  doc.text(`Category: ${diagnosisData.disease_category || 'Unknown'}`, infoX + 3, currentY + 35);
  doc.text(`Severity: ${diagnosisData.severity_analysis?.classification || diagnosisData.severity || 'Unknown'}`, infoX + 3, currentY + 41);

  currentY += boxH + 12;

  // 2. PLANT, DISEASE & SEVERITY TABLE
  addSectionTitle('2. Identification, Pathogen & Severity Analysis');
  const disInfo = diagnosisData.disease_info || {};
  const sevInfo = diagnosisData.severity_analysis || {};
  const srInfo = diagnosisData.species_resolution || {};
  const resolvedProf = (diagnosisData.resolved_species && typeof diagnosisData.resolved_species === 'object')
    ? diagnosisData.resolved_species
    : (srInfo.resolved_species_profile || null);
  const plantSummaryLabel = resolvedProf
    ? `${resolvedProf.common_name} (${resolvedProf.scientific_name} — ${resolvedProf.family})`
    : 'Plant Identification Uncertain (Not Confirmed)';
  const srText = srInfo.status
    ? `${srInfo.status.toUpperCase()} | Vision: ${srInfo.gemini_prediction?.species || 'N/A'} | v1 CNN: ${srInfo.cnn_prediction?.species || 'N/A'} (${srInfo.cnn_prediction?.confidence != null ? `${Math.round(srInfo.cnn_prediction.confidence * 100)}%` : '—'})${srInfo.v2_prediction?.species ? ` | v2 CNN: ${srInfo.v2_prediction.species}` : ''}`
    : 'Not recorded';
  autoTable(doc, {
    startY: currentY,
    margin: { left: margin, right: margin },
    head: [['Metric', 'Measured / Verified Output']],
    body: [
      ['Plant Species & Confidence', `${plantSummaryLabel} (${diagnosisData.botanical_host?.confidence_percent != null ? `${diagnosisData.botanical_host.confidence_percent}%` : 'Visual ID / Uncalibrated'})`],
      ['Species Resolution', srText],
      ['Disease Prediction & Confidence', `${diagnosisData.diagnosis_performed ? diagnosisData.disease : 'Withheld / Unavailable'} (${diagnosisData.confidence != null ? `${diagnosisData.confidence}% CNN softmax` : 'Not scored'})`],
      ['Pathogen & Disease Category', `${disInfo.pathogen || diagnosisData.scientific_name || 'Unconfirmed'} — ${disInfo.category || diagnosisData.disease_category || 'Unknown'}`],
      ['Disease Severity (Distinct from Confidence)', `${sevInfo.classification || diagnosisData.severity || 'Unknown'} | Affected Area: ${sevInfo.affected_area_percentage != null ? `${sevInfo.affected_area_percentage}%` : 'Not reliably estimated'}`],
      ['Severity Assessment Note', sevInfo.note || 'Severity could not be reliably estimated from this image.'],
      ['Environmental Conditions & Transmission', `${disInfo.environmental_conditions || 'Requires inspection'} | Transmission: ${disInfo.transmission || 'Not confirmed'}`],
      ['Progression & Crop Impact', `${disInfo.progression || 'Unverified'} | Impact: ${disInfo.crop_impact || 'Consult local specialist'}`],
    ],
    theme: 'grid',
    headStyles: { fillColor: [6, 95, 70], textColor: 255, fontSize: 8.5 },
    styles: { fontSize: 8, cellPadding: 2.3, textColor: [30, 41, 59] },
    columnStyles: { 0: { cellWidth: 58, fontStyle: 'bold' } },
  });
  currentY = doc.lastAutoTable.finalY + 6;
  drawHeaderAndFooter(doc.internal.getNumberOfPages());

  // 3. VISIBLE SYMPTOMS & CAUSES
  addSectionTitle('3. Visual Observations, Symptoms & Possible Causes');
  const syms = Array.isArray(diagnosisData.symptoms) && diagnosisData.symptoms.length > 0
    ? diagnosisData.symptoms.join('; ')
    : (diagnosisData.visual_symptoms?.description || diagnosisData.visual_analysis?.visible_characteristics || diagnosisData.description || 'Not available');
  addWrappedBlock('Observed Symptoms / Visual Appearance', syms);
  addWrappedBlock('Causes & Differentials', Array.isArray(disInfo.causes) ? disInfo.causes.join('; ') : (diagnosisData.causes || 'Requires verification'));
  if (diagnosisData.diagnosis_performed !== false && diagnosisData.final_description?.summary) {
    addWrappedBlock('Diagnostic Summary', diagnosisData.final_description.summary);
  }

  // 4. TREATMENT RECOMMENDATIONS (A-E)
  addSectionTitle('4. Recommended Disease Treatment & Recovery Plan');
  const treat = diagnosisData.treatment || {};
  const follow = treat.follow_up || diagnosisData.follow_up || {};
  autoTable(doc, {
    startY: currentY,
    margin: { left: margin, right: margin },
    head: [['Treatment Track', 'Specific Actionable Guidance']],
    body: [
      ['A. Immediate Actions', (treat.immediate_actions || []).join('; ') || 'Inspect neighboring plants and avoid overhead wetting.'],
      ['B. Organic & Biological', (treat.biological || diagnosisData.organic_remedies || []).join('; ') || diagnosisData.organic_remedy || 'Not available — verify with extension office.'],
      ['D. Preventive Measures', (treat.prevention || diagnosisData.prevention || []).join('; ') || diagnosisData.cultural_remedy || 'Maintain clean tools, spacing, and drainage.'],
      ['E. Recovery & Follow-up', `Schedule: ${follow.monitoring_schedule || 'Inspect every 3–5 days'} | Improvement: ${follow.signs_of_improvement || 'Clean new growth'} | Worsening: ${follow.signs_of_worsening || 'Spreading lesions'}`],
    ],
    theme: 'grid',
    headStyles: { fillColor: [5, 150, 105], textColor: 255, fontSize: 8.5 },
    styles: { fontSize: 7.8, cellPadding: 2.3, textColor: [30, 41, 59] },
    columnStyles: { 0: { cellWidth: 48, fontStyle: 'bold' } },
  });
  currentY = doc.lastAutoTable.finalY + 6;
  drawHeaderAndFooter(doc.internal.getNumberOfPages());

  // 5. CHEMICAL RECOMMENDATIONS (GATED)
  addSectionTitle('5. Chemical Treatment Options & Regulatory Intervals');
  const isChemAllowed =
    diagnosisData.chemical_treatments_allowed !== false &&
    diagnosisData.status !== 'Healthy' &&
    diagnosisData.status !== 'uncertain' &&
    !diagnosisData.unsupported &&
    diagnosisData.diagnosis_performed !== false;
  const chemRows = isChemAllowed && (diagnosisData.active_ingredients || diagnosisData.chemical_remedies || []).length > 0
    ? (diagnosisData.active_ingredients || diagnosisData.chemical_remedies).map((c) => [
        c.name || 'Unspecified',
        c.frac_group || 'N/A',
        c.dosage_knapsack || 'Follow label',
        c.dosage_broadcast || 'Follow label',
        c.phi || 'Check label',
        c.rei || 'Check label',
      ])
    : [[diagnosisData.chemical_notice || 'Chemical treatment withheld — verified diagnosis required.', '—', '—', '—', '—', '—']];

  autoTable(doc, {
    startY: currentY,
    margin: { left: margin, right: margin },
    head: [['Active Ingredient', 'FRAC', 'Knapsack Rate', 'Field Rate', 'PHI', 'REI']],
    body: chemRows,
    theme: 'striped',
    headStyles: { fillColor: [15, 118, 110], textColor: 255, fontSize: 8 },
    styles: { fontSize: 7.5, cellPadding: 2.2, textColor: [30, 41, 59] },
  });
  currentY = doc.lastAutoTable.finalY + 6;
  drawHeaderAndFooter(doc.internal.getNumberOfPages());

  // 6. SMART AGRICULTURAL DOSAGE CALCULATION (Uses exact shared calculator state; zero duplicate math)
  addSectionTitle('6. Smart Agricultural Dosage Calculation');
  const calc = options.calculatorResult;
  if (calc && calc.valid) {
    autoTable(doc, {
      startY: currentY,
      margin: { left: margin, right: margin },
      head: [['Dosage Parameter', 'Verified Calculated Output']],
      body: [
        ['Crop & Target Disease', `${calc.cropName || diagnosisData.crop || 'Unknown'} — ${calc.diseaseName || diagnosisData.disease || 'Unknown'}`],
        ['Selected Product & Ingredient', `${calc.productName || 'Unspecified'} (Active: ${calc.activeIngredient || 'N/A'})`],
        ['Formulation & Verified Rate', `${calc.formulation || 'N/A'} | ${calc.applicationRate} ${calc.rateUnit}`],
        ['Field Area & Spray Volume', `${calc.fieldArea} ${calc.areaUnit} (${calc.areaHectares} ha) | Spray Water: ${calc.totalWaterLiters != null ? `${calc.totalWaterLiters} L (${calc.sprayVolumePerHa} L/ha)` : 'Not specified'}`],
        ['Total Product Required', `${calc.totalProductDisplay}`],
        ['Tank Capacity & Loads', `${calc.tankCapacity} L tank | Total Loads: ${calc.tankLoads != null ? calc.tankLoads : 'N/A'} (${calc.fullTanks ?? 0} full, ${calc.partialTankWater > 0 ? `1 partial ${calc.partialTankWater} L` : 'no partial'})`],
        ['Product Per Full / Partial Tank', `Full tank: ${calc.productPerFullTankDisplay || 'N/A'} | Final partial tank: ${calc.partialTankWater > 0 ? calc.productForPartialTankDisplay : 'None'}`],
        ['Estimated Product Cost', calc.estimatedCost != null ? `${calc.estimatedCost}` : 'Not entered'],
        ['Label Source & Mode', `${calc.labelSource || 'Registered Label'} (${calc.sourceMode === 'calculation_only_unverified' ? 'Calculation-Only Manual Mode' : 'Verified Server Label'})`],
      ],
      theme: 'grid',
      headStyles: { fillColor: [30, 64, 175], textColor: 255, fontSize: 8 },
      styles: { fontSize: 7.5, cellPadding: 2.2 },
      columnStyles: { 0: { cellWidth: 55, fontStyle: 'bold' } },
    });
    currentY = doc.lastAutoTable.finalY + 5;
    drawHeaderAndFooter(doc.internal.getNumberOfPages());
  } else {
    addWrappedBlock('Calculator Status', 'Not calculated — open Smart Agricultural Dosage Calculator in FloraScan studio and select a verified product & field area.');
  }

  // 7. NEARBY AGRICULTURAL ASSISTANCE
  addSectionTitle('7. Agricultural Assistance & Nearby Centers');
  const centers = options.nearbyCenters?.results || [];
  if (centers.length > 0) {
    autoTable(doc, {
      startY: currentY,
      margin: { left: margin, right: margin },
      head: [['Center Name', 'Category', 'Address', 'Distance', 'Phone']],
      body: centers.slice(0, 6).map((c) => [
        c.name,
        c.category,
        c.address,
        c.distance_km != null ? `${c.distance_km} km` : '—',
        c.phone || 'Not listed',
      ]),
      theme: 'grid',
      headStyles: { fillColor: [5, 150, 105], textColor: 255, fontSize: 8 },
      styles: { fontSize: 7.5, cellPadding: 2.2 },
    });
    currentY = doc.lastAutoTable.finalY + 5;
    drawHeaderAndFooter(doc.internal.getNumberOfPages());
  } else {
    addWrappedBlock('Nearby Centers', 'Not retrieved — use "Find Agricultural Assistance Near Me" in the app to search local KVKs, labs, and dealers.');
  }

  // 8. IMPORTANT NOTES, LIMITATIONS & SOURCES
  addSectionTitle('8. Important Notes, Model Limitations & Sources');
  addWrappedBlock('Uncertainty & Limitations', diagnosisData.safety_message || diagnosisData.uncertainty?.reason || 'Single-image visual screening cannot replace laboratory pathogen culturing.');
  addWrappedBlock('Sources', (diagnosisData.sources || []).join('; ') || 'FloraScan Agronomic Advisory & ICAR/KVK Practices');

  const diseaseSafe = (diagnosisData.disease || diagnosisData.crop || 'Specimen').replace(/[^a-zA-Z0-9]/g, '_').slice(0, 48);
  const filename = `FloraScan_Report_${diseaseSafe}_${Date.now().toString().slice(-6)}.pdf`;
  doc.save(filename);
  return filename;
}
