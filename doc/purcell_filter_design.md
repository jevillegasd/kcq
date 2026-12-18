# Purcell filter design notes

Design reference for the readout chain: qubit → readout resonator → Purcell filter → feed line.
It is distilled from F. Swiadek, *PhD thesis* (ETH Zürich): §2.1 *Coplanar Waveguide
Architecture*, §2.5 *Qubit Readout* and Chapter 4 *Readout of Superconducting Qubits with
Dedicated Purcell Filters*. Equation numbers `(2.xx)` and `(4.xx)` refer to that thesis. The
PDF is not in this repo. Its page numbers are offset: **PDF page = printed page + 24**.

kcq implements the layout as the `HammerCoupler`, `HuggerCoupler` and `PurcellReadout` PCells
(§9). This note is the physics behind their parameters.

Each formula marked **✔** has been checked numerically against the thesis's own example values
(see [Errata](#errata-and-inconsistencies-found-in-the-source)). A formula marked **⚠** is
corrected here or needs care.

---

## 1. Topology

```text
 feed line ──Lin──Cin──[Z0, L¹fdl]──┬──[Z0, L²fdl]── ... ──Lout──▶
                                     │  T-junction on the feed line
                              "hugger" coupler   Cpf (pad-to-pad), Cpfg / Cpff (pads to ground)
                                     │
                        Purcell filter: λ/4 CPW, shorted end
                          Lpf  (hugger reference plane → T-junction)
                          ├── "hammer" coupler  Cpr (pad-to-pad), Cprg (each pad to ground)
                          Lpfg (T-junction → ground) + Lpfe (short-end correction)
                                     │
                       readout resonator: λ/4 CPW, shorted end
                          Lrr  (T-junction → qubit coupling pad), ends at Cqbr
                          Lrrg (T-junction → ground) + Lrre (short-end correction)
                                     │
                                   qubit   Cqbr (qubit–resonator pad), Cqbg, Cqbrg, CΣ total
```

- Both resonators are **λ/4 lines shorted at one end**. Each is tapped part-way along its
  length by a T-junction that carries the inter-resonator "hammer" coupler. So each
  resonator is defined by two lengths plus a short-end correction: Lrr + Lrrg + Lrre for the
  readout resonator and Lpf + Lpfg + Lpfe for the filter (Fig. 2.29).
- The qubit couples **capacitively** to the open end of the readout resonator.
- The readout resonator couples to the filter through the **"hammer" coupler**
  (strength J). The filter couples to the feed line through the **"hugger" coupler**
  (rate κp).
- Air-bridges (C_AB ≈ 0.654 fF each, shunt to ground, ~1 µm high) sit along every line and
  at every T-junction. The ABCD model includes them.
- Up to **6 readout circuits share one feed line**, spaced about 200 MHz apart. Interleaving
  across feed lines gives about 50 MHz spacing chip-wide.
- Feed-line input: an on-chip series capacitor C_in ≈ 50 fF. It makes the signal travel one
  way, towards the output. Wirebonds add L_in = L_out ≈ 0.33 nH (three 1 nH bonds in parallel).

## 2. Typical targets (thesis architecture)

| Quantity | Typical value | Source |
|---|---|---|
| Qubit frequency ω_q/2π | 4.0–6.0 GHz | §2.5.5 |
| Readout frequency ω_r/2π | 6.0–7.5 GHz | §2.5.5 |
| Dispersive shift 2χ/2π | 2–10 MHz; > 5 MHz is the goal | §2.5.1, Fig. 2.28 |
| Qubit–resonator coupling g̃/2π | ≈ 180 MHz | §2.5.5 |
| Resonator–filter coupling J/2π | ≈ 15–21 MHz | §2.5.5, Tables 2.4, 4.2 |
| Filter–feed-line rate κp/2π | ≈ 35–60 MHz designed; 28–136 MHz measured (**not** 50 kHz, see errata) | Tables 2.4, 4.2 |
| Filter frequency ω_p | ≈ the *dressed* readout frequency ω_r^g; measured 10–20 MHz above it | §2.5.5, Table 2.4, Fig. 4.6 |
| Critical photon number | n_crit ≳ 3 for the SNR model to hold | §4.4 |
| Purcell-limited T1 | > 500 µs (vs. < 10 µs without a filter) | Fig. 2.28(c) |
| Qubit T1 being protected | 40–80 µs | §2.5.5 |

Table 2.4 (feed line 8 of the 43-qubit device) is a complete worked example: Cpf ≈ 37–49 fF,
Cpfg ≈ 78–99 fF, Cpr ≈ 2.4–2.8 fF, Cprg ≈ 1.8–2.4 fF, CΣ ≈ 117 fF, Lpf = 1200 µm,
Lpfg ≈ 1840–2300 µm, Lrr ≈ 1300 µm, Lrrg ≈ 2300–2750 µm, Lpfe = Lrre = 2.625 µm.

## 3. Transmission-line equations

### Characteristic impedance (2.2)–(2.8) ✔

Centre width w, gap s, substrate thickness h (the text calls it d), relative permittivity ε_r:

$$
Z_0=\frac{30\pi}{\sqrt{\varepsilon_\mathrm{eff}}}\frac{K(k_0')}{K(k_0)},\qquad
\varepsilon_\mathrm{eff}=1+\frac{\varepsilon_r-1}{2}\frac{K(k_1)}{K(k_1')}\frac{K(k_0')}{K(k_0)}
$$

$$
k_0=\frac{w}{w+2s},\quad k_1=\frac{\sinh(\pi w/4h)}{\sinh(\pi(w+2s)/4h)},\quad k'=\sqrt{1-k^2}
$$

K is the complete elliptic integral of the first kind (in SciPy, `ellipk(k**2)`: SciPy takes
m = k²). **ε_r = 11.45** (cold silicon) reproduces the thesis's Z0 = 49.67 Ω for
w = 10 µm, s = 5.5 µm, h = 550 µm. Practical range: 40–100 Ω.

### Electrical length (2.10)–(2.13)

$$
L_\theta=\beta l,\qquad \beta=\frac{\omega}{v_\mathrm{ph}},\qquad
l=\frac{L_{\deg}\,v_\mathrm{ph}}{2\pi f_0}\cdot\frac{\pi}{180^\circ}
$$

Tools such as AWR take degrees, while analytic formulas use radians. Convert carefully.

### Phase velocity (§2.1.4)

- In theory v_ph = c/√ε_eff ≈ **120.2 Mm/s** for these geometries.
- **Measured: v_ph = 117.8 Mm/s.** This value is used for every design in the thesis. It
  comes from Nb, 125–150 nm thick, on Si; the ~2 % shortfall is mostly kinetic inductance.
  Measurements across samples spread by about 1.2 % (Table 2.1).
- Sensitivity: Δv_ph = 0.1 Mm/s → Δf_r ≈ 6 MHz at 7 GHz. **v_ph is the dominant source of
  frequency error.** Calibrate it on your own stack with a set of test resonators of
  different lengths.

### λ/4 resonator with capacitive loading (2.25) ⚠ corrected

$$
\omega_r=\frac{\pi}{2\left(\dfrac{L_r}{v_\mathrm{ph}}+Z_0\,(C_\mathrm{pr}+C_\mathrm{prg})\right)}
$$

The thesis prints a **minus** sign. With the plus sign, the thesis's own example
(L_r = 4 mm, v_ph = 115 Mm/s, C_pr = 5 fF, C_prg = 10 fF) gives 7.036 GHz, matching Fig. 2.8(b).
The minus sign gives 7.35 GHz. Capacitance at the open end makes the line electrically
longer and so lowers the frequency.

Without loading: f = v_ph / 4l (λ/4) and f = v_ph / 2l (λ/2).

### End corrections (§2.1.3)

- Open end: add l_e = (w + 2s)/4.
- Shorted end: add l_e = (w + 2s)/8. For w = 10, s = 5.5 this is **2.625 µm**, which equals
  Lpfe and Lrre in Table 2.4 ✔.

### External coupling of a single resonator (§2.5.2)

λ/4 resonator of impedance Z0, coupled through C_κ to an environment of impedance Z_e:

$$
\kappa=\frac{4C_\kappa^2 Z_0 Z_e\,\omega_r^3}{\pi}
$$

### Series input capacitor (2.121)

$$
|S_{21}|=\frac{2Z_0C_\mathrm{in}\omega}{1+4(Z_0C_\mathrm{in}\omega)^2}\sqrt{1+4(Z_0C_\mathrm{in}\omega)^2}
$$

Raising C_in from 44 fF to 73 fF lowers the insertion loss from 14.2 dB to 10 dB.

## 4. Qubit–readout equations

### Coupling from capacitance (2.119)–(2.120) ✔

$$
\tilde g=4e\,\omega_r\frac{C_\mathrm{qbr}}{C_\Sigma}\sqrt{\frac{Z_0}{h}},\qquad
g=\tilde g\left(\frac{E_J}{32E_C}\right)^{1/4}
$$

Here **h is Planck's constant, not ħ**. With Table 2.4 Qubit 35 (C_qbr = 17.95 fF,
CΣ = 117.30 fF, ω_r/2π = 6.671 GHz, Z0 = 50 Ω) this gives g̃/2π = 180 MHz. This formula holds
only for the fundamental mode of a λ/4 resonator. CΣ is the total qubit capacitance (Eq. 2.68).

### Dispersive regime (2.101)–(2.105)

Detuning Δ_qr = ω_q − ω_r, anharmonicity α ≈ −E_C.

$$
\chi=-\frac{g^2E_C}{\Delta_{qr}(\Delta_{qr}-E_C)},\qquad
\tilde\omega_{r,q}=\frac{\omega_r+\omega_q\pm\sqrt{\Delta_{qr}^2+4g^2}}{2}
$$

⚠ The dressed *resonator* frequency is the branch closer to ω_r. Here ω_q < ω_r, so that is
the **+** branch. The thesis gives the − sign to ω̃_r (Eq. 2.101), which is correct only for
ω_q > ω_r. Its Fig. 2.27(a) plots the + branch (ω_r^g > ω_r^b).

- The resonator shifts by 2χ between qubit states g and e.
- For the best SNR, drive at ω_d = ω̃_r + χ, the midpoint of the two qubit-conditioned peaks.
- The dispersive picture breaks down above n_crit = Δ_qr²/4g̃² photons.
- Assignment fidelity bound: F ≈ ½[1 + erf(√(SNR/8))] (2.118).

### Purcell decay without and with a filter (§2.5.2, Eq. 2.112) ✔

Without a filter, the resonator linewidth κ gives the qubit a decay rate

$$
\Gamma_\kappa=\kappa\left(\frac{g}{\Delta_{qr}}\right)^2
$$

With a band-pass Purcell filter (inter-resonator coupling J, filter linewidth κp):

$$
\kappa_r=\frac{4J^2}{\kappa_p},\qquad
\gamma_r=\kappa_p\frac{J^2}{\Delta_{qr}^2}\frac{g^2}{\Delta_{qr}^2}
=\frac{\kappa_r}{4}\frac{g^2}{\Delta_{qr}^2}\frac{\kappa_p^2}{\Delta_{qr}^2}
$$

At a fixed κ_r the filter suppresses qubit decay by a factor of **κp²/(4Δ_qr²)**. Typical
values (κp = 50 MHz, J = 20 MHz, g = 180 MHz, Δ = 1.5 GHz, all ÷2π) give
T1,Purcell ≈ 1.2 ms.

⚠ Both formulas assume **κp ≫ J**. The thesis actually runs at **κp ≈ 2–3 J**, where the
readout resonator and the filter hybridize into two readout modes. Use these formulas for
first sizing. Then check with the full transmission model (below, and Chapters 3–4 /
Swiadek et al. 2024).

### Measured-spectrum model, for extracting J and κp from data (2.137)

$$
|S_{21}(\omega)|=\left|B\left(1-Ae^{i\phi}\frac{2i\kappa_p(\omega_r-\omega)}
{4J^2+\big(2i(\omega_p-\omega)+\kappa_p\big)\,2i(\omega_r-\omega)}\right)\right|
$$

This assumes no internal loss. A, B and φ fit the background, the depth and the asymmetry.

## 5. Hybridized readout modes (Chapter 4)

The thesis operates at κp ≈ 2–3 J. The readout resonator and the filter then form two normal
modes that both carry the readout signal. Chapter 4 treats this regime exactly at low power.

### Purcell protection, full form (4.6) ⚠ corrected

$$
\Gamma_p^{T_1}=\frac{g^2J^2\kappa_p}{\Delta_{qr}^2\left(\Delta_{qp}^2+(\kappa_p/2)^2\right)},
\qquad \Delta_{qp}=\omega_q^b-\omega_p,\ \Delta_{qr}=\omega_q^b-\omega_r^b
$$

The thesis prints the denominator as Δ_qr(Δ_qp + (κp/2)²), which adds a frequency to a
frequency squared. The form above has consistent units and reduces to (2.112) when
Δ_qp ≈ Δ_qr ≫ κp. Design rule from the same page: **J² ≪ Δ_qp·Δ_qr**.

Lamb shifts (4.7): ω̄_q ≈ ω_q^b + g²/Δ_qr and ω_r^g ≈ ω_r^b − g²/Δ_qr. With the qubit below
the resonator (Δ_qr < 0), **the dressed resonator sits above its bare frequency.** This
confirms the branch correction to (2.101).

### Two coupled linear oscillators (4.14), the model to simulate

Low power (n ≪ n_crit). α is the resonator amplitude, β the filter amplitude, and the drive
ℰ enters through the filter. With qubit state q ∈ {g, e}:

$$
\frac{d}{dt}\begin{bmatrix}\alpha_q\\ \beta_q\end{bmatrix}
=-i\begin{bmatrix}\Delta_r^{q} & J\\ J & \Delta_p-i\kappa_p/2\end{bmatrix}
\begin{bmatrix}\alpha_q\\ \beta_q\end{bmatrix}+\begin{bmatrix}0\\ \mathcal{E}\end{bmatrix},
\qquad \Delta_r^{q}=\omega_r^{q}-\omega_d,\ \Delta_p=\omega_p-\omega_d,\ \omega_r^e=\omega_r^g+2\chi
$$

The steady state (4.15) is β_ss = −iℰΔ_r / (Δ_r(Δ_p − iκp/2) − J²). The SNR is
2ηκp ∫|β_e − β_g|² dt (4.2). The thesis's closed form for it, the "Swiadek formula" (4.96),
fills a page. It agrees with numerical integration of (4.14) (Fig. 4.4), so for design work
**integrate (4.14) numerically** rather than transcribe (4.96). The coupling J depends only
weakly on the qubit state, J_g,e = J[1 − λ²/2 − 2λλ′⟨b†b⟩] with λ = g/Δ_qr (4.11), so take
J_g,e ≈ J.

### Normal modes (4.17)–(4.19)

With δ_q = ω_r^q − ω_p, the two modes l (resonator-like) and h (filter-like) have

$$
\omega_{l,h}^{q}=\frac{\Delta_r^{q}+\Delta_p}{2}\mp\frac{1}{2}\,\Re\sqrt{\left(\delta_q+i\frac{\kappa_p}{2}\right)^2+4J^2},
\qquad
\kappa_{l,h}^{q}=\frac{\kappa_p}{2}\pm\Im\sqrt{\left(\delta_q+i\frac{\kappa_p}{2}\right)^2+4J^2}
$$

These are detunings from ω_d. The total dispersive shift splits between the two modes,
χ = χ_l + χ_h (4.19).
Measured example, Qubit 1 (Fig. 4.6): 2χ_l/2π = −22.2 MHz and 2χ_h/2π = −1.5 MHz, with
ω_r^g/2π = 7063.5, ω_p/2π = 7074.5, J/2π = 20.7, κp/2π = 72.4 MHz.

### What Chapter 4 adds for design

- Choose the drive frequency to maximize |S_e − S_g| at the output. It sits near one of the
  two normal modes, not at the bare ω_r (Fig. 4.2).
- Measured operating points (Table 4.2, four qubits): J/2π = 18.7–20.9 MHz and κp/2π = 41–136
  MHz. The filter is detuned from the resonator by about +10 MHz.
- The SNR model is accurate for n_crit ≳ 3. Below that, the dispersive picture fails.
- The assignment error is a ≈ ½[1 − erf(√(SNR/8))] + τ/(2T1) (4.1, 4.100). In this work T1 is
  the limit, not the SNR.
- On the 17-qubit device, the **qubit** frequencies came out about 500 MHz above design (§4.2.2).
  This concerns the junctions, not the resonators, but it moves Δ_qr and therefore χ and the
  Purcell rate. Leave margin.

## 6. Coplanar couplers (§2.1.2)

Two coupler families. Their pad-to-pad capacitance scales linearly with pad area:

| Coupler | Used for | Size knob | Aspect rule (µm) | Capacitances |
|---|---|---|---|---|
| **"Hammer"**: two symmetric facing pads | Readout resonator ↔ filter (J) | pad size s_ha, across the line | w_ha = √(10·s_ha), along the line | Cpr (pad-to-pad), Cprg (each pad to ground) |
| **"Hugger"**: a C-shaped pad wraps a rectangular one | Filter ↔ feed line (κp) | inner pad length w_hu, across the line | s_hu = 3.2·√(w_hu − 10), along the line | Cpf (pad-to-pad), Cpfg (C pad, filter side) ≫ Cffg (inner pad, feed side) |

The rules reproduce the thesis figures: s_ha = 27.3 / 86.3 µm gives w_ha = 16.5 / 29.4 µm. The
C-shaped outer pad carries most of the capacitance to ground, so it goes on the **filter side**
and the inner pad on the **feed-line side**. Table 2.4's "Cpff" is this inner-pad term Cffg,
which is slightly negative after subtraction (about −6 fF, Fig. 2.4(d)).

Rough sizes for the thesis targets, read off Figs. 2.3(d) and 2.4(d): C_pr ≈ 2.5 fF needs
s_ha ≈ 30 µm, and C_pf ≈ 45 fF needs w_hu ≈ 200 µm. These are the PCell defaults. They are for
the thesis's Nb on 550 µm Si.

There is **no closed-form formula**. Capacitances come from electrostatic FEM (Ansys Maxwell
or COMSOL) over a range of sizes and are then interpolated. To extract them cleanly:

1. Extend the attached CPW stubs well beyond the coupler. This makes the termination
   parasitics (C_prt, C_pft) independent of coupler size.
2. Simulate a bare CPW of the same extension to get C_cpw and C_prt.
3. Subtract both from the simulated pad-to-ground total, leaving C_prg or C_pfg.

The reference plane is the mid-plane of the coupler. Lengths Lpf etc. are measured from it.
The thesis gives these curves only as plots (Figs. 2.3(d), 2.4(d)), not as tables. **kcq
needs its own calibration for its own stack.**

## 7. Circuit simulation: the ABCD cascade (2.122)–(2.136)

J and κp have no simple formula in terms of geometry. The thesis builds the whole circuit as
a cascade of 2×2 ABCD matrices, computes S21, and fits it with (2.137). The building blocks:

| Element | ABCD matrix |
|---|---|
| Series impedance Z (series C: Z = 1/iωC; series L: Z = iωL) | `[[1, Z], [0, 1]]` |
| Shunt admittance Y (shunt C: Y = iωC) | `[[1, 0], [Y, 1]]` |
| Line section (Z0, electrical length θ = ωl/v_ph) | `[[cos θ, i Z0 sin θ], [i sin θ / Z0, cos θ]]` |

Procedure:

1. **Readout resonator, qubit side.** Series Cqbr and Cqbg. Convert to Y (2.124) and add the
   shunt Cqbrg and 2·C_AB in parallel (2.125). Convert back (2.126). Cascade the line Lrr and
   a shunt C_AB (2.127). The end is shorted, so Z_rq,1 = B/D (2.128).
2. **Readout resonator, ground side.** Line Lrrg, shunt C_AB pairs, line Lrre, shorted:
   Z_rq,2 = B/D (2.129)–(2.130).
3. **Hammer coupler.** Shunt C_AB, shunt Cprg, series Cpr, shunt C_AB, shunt Cprg, then the
   two resonator arms (shunt 1/Z_rq,2 and series Z_rq,1) → Z_pr (2.131)–(2.132).
4. **Purcell filter.** Shunt C_AB, shunt Cpff, series Cpf, shunt Cpfg, shunt C_AB, line Lpf,
   shunts C_AB, the shunt branch 1/Z_pr, line Lpfg, shunt C_AB, line Lpfe, shorted → Z_rc
   (2.133)–(2.134).
5. **Feed line.** Series L_in, series C_in, line L¹fdl, shunt C_AB, the shunt branch 1/Z_rc,
   shunt C_AB, line L²fdl, series L_out (2.135). With several readout circuits, add one shunt
   branch Z_rc,i per circuit, each between its own feed-line sections.
6. **Transmission.** S21 = 2 / (A + B/Z0 + C·Z0 + D) (2.136).

⚠ In (2.135) the printed feed-line air-bridge factors are *series*
`[[1, 1/iωC_AB], [0, 1]]`. Fig. 2.29(a) draws them as shunts to ground. A 0.65 fF *series*
capacitor (|Z| ≈ 35 kΩ at 7 GHz) would block the line, so use the shunt form
`[[1, 0], [iωC_AB, 1]]`.

Example feed-line section lengths (feed line 8, 43-qubit device): C_in = 50 fF,
L¹…⁷fdl = 1474.14, 1643.96, 11943.61, 11027.39, 12360.17, 11387.33, 4847.80 µm.

## 8. Design procedure (synthesized)

1. **Frequency plan.** Place qubits in 4–6 GHz and readout in 6–7.5 GHz. Use ≤ 6 resonators
   per feed line, about 200 MHz apart. Keep |Δ_qr| ≳ 1–1.5 GHz.
2. **Pick g̃** for the required 2χ, using (2.105) at the qubit's readout bias point. About
   180 MHz gives 2χ/2π > 5 MHz for ω_q/2π > 5.5 GHz.
3. **Size C_qbr** from g̃ using (2.119), given CΣ from the qubit design.
4. **Pick κ_r and the filter.** Choose J ≈ 15–20 MHz and κp ≈ 2–3 J. Check that
   T1,Purcell from (4.6) is well above the qubit's T1, that J² ≪ Δ_qp·Δ_qr, and that
   n_crit ≳ 3. Check the SNR within the integration time by integrating (4.14) (§5).
5. **Readout resonator length.** Aim the *dressed* frequency at the target. Start from (2.25)
   with all open-end loading capacitance included, then add l_e = (w+2s)/8 at the short.
   Choose the tap point (Lrr / Lrrg split) for the hammer coupler.
6. **Filter length.** Set ω_p ≈ ω̃_r: the filter tracks the Lamb-shifted resonator, not the
   bare one. Choose the hugger reference plane and tap point (Lpf / Lpfg split).
7. **Couplers.** Use the FEM calibration curves to turn J into Cpr (hammer size s_ha) and κp
   into Cpf (hugger width w_hu).
8. **Verify the whole feed line** with the ABCD model, with all air-bridges included.
   Iterate lengths and coupler sizes until the simulated ω_r, ω_p, J, κp fitted with (2.137)
   hit their targets. Expect a residual 10–20 MHz between simulation and measurement
   (Table 2.4, mostly v_ph uncertainty).

## 9. Mapping to kcq

Characteristic impedance of kcq's CPW types, from (2.2) with ε_r = 11.45. The result changes
by < 0.01 Ω between h = 550 µm and 675 µm, since h ≫ w + 2s:

| kcq `<cpw>` (waveguides.xml) | w (µm) | s (µm) | Z0 (Ω) |
|---|---|---|---|
| `feedline` | 15.5 | 7.0 | 46.93 |
| `resonator` | 10.0 | 6.0 | 50.94 |
| `flux_line` | 3.0 | 2.0 | 52.52 |
| *(thesis standard)* | 10.0 | 5.5 | 49.67 |

### The kcq stack vs. the thesis stack

| | Thesis | kcq |
|---|---|---|
| Metal | Nb, 125–150 nm | Al, 200 nm |
| Substrate | Si, 550 µm | High-resistivity Si, 650 µm |
| Resonator CPW (w / s) | 10 / 5.5 µm, Z0 = 49.7 Ω | 10 / 6 µm, Z0 = 50.9 Ω |
| Phase velocity | 117.8 Mm/s, measured | Not measured yet; estimate ≈ 119 Mm/s |

- **Substrate thickness does not matter for Z0 or v_ph here.** It enters (2.7) only through
  π(w+2s)/4h, which is tiny for h = 650 µm. Package-box modes are a separate concern.
- **Phase velocity.** The geometric value is c/√ε_eff = 120.2 Mm/s. Kinetic inductance lowers
  it. A thin-film estimate (London depth 50–100 nm, sheet inductance μ0λ·coth(t/λ)) puts the
  kinetic fraction at about 1.5–3.5 % for 200 nm Al, so v_ph ≈ 118.2–119.3 Mm/s. The same
  estimate gives 118.1 Mm/s for the thesis's Nb, against 117.8 measured. **Each 1 Mm/s is
  about 60 MHz at 7 GHz**, so measure v_ph on kcq's process with test resonators of several
  lengths (§3) before trusting absolute frequencies. It belongs in technology data, not in
  Python.
- **Coupler capacitances** (Cpr/Cprg vs. s_ha; Cpf/Cpfg/Cffg vs. w_hu) must be recomputed by FEM
  for this stack *and for kcq's coupler geometry*, which follows the thesis's shapes but not
  its exact dimensions (C arm width, lead lengths).
- **Air-bridges.** kcq has layers `8/0` (landing) and `9/0` (span). C_AB ≈ 0.65 fF is specific
  to a ~1 µm-high Al/Ti/Al bridge. The PCells do not place air-bridges yet.

### What kcq implements

| Component | Where | What it draws |
|---|---|---|
| `HammerCoupler` | `tech/kcq/pcells/`, geometry in `kcq.geometry.couplers.hammer` | Two pads s_ha × w_ha across `pad_gap`, CPW leads to pins P1/P2 |
| `HuggerCoupler` | `tech/kcq/pcells/`, geometry in `kcq.geometry.couplers.hugger` | Inner pad w_hu × s_hu wrapped by a C pad; P1 = C pad (filter side), P2 = inner pad (feed side) |
| `PurcellReadout` | `tech/kcq/pcells/`, layout in `kcq.geometry.purcell_readout` | Feed-line section + hugger + filter (Lpf, Lpfg) + hammer + readout resonator (Lrr, Lrrg); pins F1/F2 (or F) and Q. The tap-to-short parts follow a meander or hand-edited paths, at fixed length |
| Exact-length serpentines | `kcq.geometry.meander` | Meanders whose rounded centerline length is exact to < 1 pm |

`PurcellReadout` measures lengths along the trace centerline, using the thesis's reference
points: Lpf from the hugger's mid-plane to the filter tap, Lrr from the readout tap to pin Q.
Routing between Q and the qubit adds to Lrr. Short ends are drawn flush (trace meets ground).
The (w+2s)/8 end correction is electrical and is not drawn.

**Bend-radius constraint.** kcq's `resonator` CPW uses Euler bends with R ≥ 50 µm (default 80).
An Euler bend extends 1.87 R from its corner, so meander pitch can't go below 187 µm (300 µm
at the default R). The thesis's meanders are much tighter. Compact readout chains need a
tighter bend spec in `waveguides.xml`, such as circular arcs of R ≈ 25–30 µm (pitch ≥ 50–60 µm).

Not implemented yet:

- choosing lengths from target frequencies, which needs the measured v_ph;
- the ABCD/S21 model of §7 and the two-mode SNR model of §5 (planned for `kcq.simulation`);
- air-bridges on the resonators and at the T-junctions.

## Errata and inconsistencies found in the source

| Where | Issue | Evidence / resolution |
|---|---|---|
| Eq. (2.25) | Sign before Z0(Cpr+Cprg) printed as −, should be + | + reproduces Fig. 2.8(b) (7.036 GHz); − gives 7.35 GHz |
| §2.5.5 text | "κp/2π ≈ 50 kHz" | Table 2.4: κp/2π = 28–63 **MHz**. kHz is a typo. |
| Eq. (2.135) | Feed-line C_AB written as series elements | Fig. 2.29(a) shows them as shunts; a series 0.65 fF would block the line |
| Eqs. (2.101)/(2.102) | ω̃_r / ω̃_q branch labels assume ω_q > ω_r | The thesis's regime is ω_q < ω_r; Fig. 2.27(a) uses the + branch for ω̃_r |
| Eq. (2.7) | Uses h for substrate thickness; the text calls it d | Notation only |
| Eq. (2.119) | "h" | Planck's h, not ħ: Table 2.4 Qubit 35 gives g̃/2π = 180 MHz with h, 450 MHz with ħ |
| Table 2.4 | Labels Cqr, Cqrg, Cqc, Cqcg, Cqg differ from the text's Cqbr, Cqbrg, Cqbg | Cqr ≡ Cqbr (it reproduces g̃ via (2.119)). The other C_qc* rows (coupler side) are not explained in §2.5. |
| Table 2.4 | Cpff is negative (≈ −6 fF) | It is the hugger's inner-pad (feed-side) term, called Cffg in Fig. 2.4(d), where it is also about −6 fF: a net value after subtracting the CPW extension and termination terms (§6) |
| Eq. (2.112) | κr = 4J²/κp and the suppression factor assume κp ≫ J | The thesis operates at κp ≈ 2–3 J. Use them for sizing only; §5 has the exact model. |
| Eq. (4.6) | Denominator Δ_qr(Δ_qp + (κp/2)²) mixes units | Use Δ_qr²(Δ_qp² + (κp/2)²), which reduces to (2.112) |
| §4.1.3 text, Fig. 4.2 | "ω_p/2π = 7.0 MHz" | 7.0 **GHz** (ω_r^g/2π = 6.98 GHz in the same list) |
| §2.1.2 text, sizing rules | Text extraction gives "w_ha = 10s_ha" and "s_hu = 3.2w_hu − 10" | The rendered page reads w_ha = √(10·s_ha) and s_hu = 3.2·√(w_hu − 10). Not a thesis error; check rendered pages, not extracted text. |
