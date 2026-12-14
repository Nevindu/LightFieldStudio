#pragma once

// Build-time ablation of the explicit isolated-brightness compression only.
// Reconstruction weights, variance estimation, the 24% prefilter blend,
// history processing, fixed ceilings and FP16 storage are independent.
#ifndef LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION
#define LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION 1
#endif
#if LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION != 0 && LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION != 1
#error LFS_SSAT_ADAPTIVE_OUTLIER_SUPPRESSION must be 0 or 1
#endif
