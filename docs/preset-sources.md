# Where the built-in presets come from

What was measured and what is assumed, for each preset. The app shows a short version.

## Films and papers

### acros-100-ii-style

Developer: d76-standard (preferred; 7¼ min, published for 4 to 10) or microfine-standard (5 to 20 min). Unofficial approximation, made from Fujifilm's datasheet AF3-0258E (February 2020). From the datasheet: the tone curves, base and fog, spectral sensitivity (a spectrogram, with its 5400 K light divided out) and granularity 7 (measured in Microfine). The sheet has no MTF chart, so the sharpness is the model's own estimate. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### aerochrome-style

Developer: e6-standard. Unofficial approximation, made from Kodak's data sheet AS-77 (TI2562) for Aerochrome III Infrared 1443. From the sheet: the tone curves, speed 40, granularity 23, the sensitivities to 900 nm, the dyes, MTF and base. False colour: infrared turns red, red turns green, green turns blue. Everything is measured behind a No. 12 filter, which the film always needs. The curves are for the AR-5 process; in E-6 the real film had more contrast. The 400 nm point of the sensitivities is from the sheet of Ektachrome EIR. Assumed: couplers, layer thickness and absorption, grain and dye cloud sizes. Infrared is estimated from the colours of the picture.

### agfa-scala-200x-style

Developer: bw-reversal. Slides in black and white. Unofficial approximation, made from Agfa's Technical Data F-SW12-E6 (August 2000). From the sheet: the standard process's tone curve, spectral sensitivity, MTF and granularity 11 at a density of 1.0. The exposure axis is about 1.7 log units off the film's speed, so it is placed at ISO 200 by the rule for slides (ISO 2240). The sheet's pushed and pulled curves are traced but not used: push and pull are the model's own. Assumed: grain sizes, antihalation, and that the first developer runs evenly (no exhaustion).

### agfa-ultra-100-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-AF-E6 (May 2003). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 3.8 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 176. The sheet prints Optima 100's characteristic curves for this film (the same to 0.03 D as in F-PF-E4), so its contrast may be wrong; the other charts are its own. The two charts disagree about D-min by an even 0.2. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfa-vista-100-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-AF-E6 (May 2003). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.0 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 204. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfa-vista-200-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-AF-E6 (May 2003). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.3 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 310. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfa-vista-400-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-AF-E6 (May 2003). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.5 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 549. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfa-vista-800-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-AF-E6 (May 2003). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 5.0 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 1037. The finished film is up to 0.04 D off the curves. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfachrome-rsx-ii-100-style

Developer: e6-standard. Unofficial approximation, made from Agfa's Technical Data F-PF-E4 (August 2004). From the sheet: characteristic curves (Status A), spectral sensitivities, the three dyes and their neutral, one MTF curve for the whole film and granularity 10. The exposures are used as printed. Agfa prints the same sensitivities and dyes for RSX II 50. Assumed, as for the other slide films: which layer inhibits which, the first developer's fog, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds.

### agfachrome-rsx-ii-200-style

Developer: e6-standard. Unofficial approximation, made from Agfa's Technical Data F-PF-E4 (August 2004). From the sheet: characteristic curves (Status A), spectral sensitivities, the three dyes and their neutral, one MTF curve for the whole film and granularity 12. The exposures are used as printed. Its MTF curve falls from the start, so it can't be split into blur and edge effect: the edge effect is RSX II 50's. Assumed, as for the other slide films: which layer inhibits which, the first developer's fog, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds.

### agfachrome-rsx-ii-50-style

Developer: e6-standard. Unofficial approximation, made from Agfa's Technical Data F-PF-E4 (August 2004). From the sheet: characteristic curves (Status A), spectral sensitivities, the three dyes and their neutral, one MTF curve for the whole film and granularity 10. The exposures are used as printed. The lowest value on the sensitivity axis is misprinted -0.1 and read as -1.0. Assumed, as for the other slide films: which layer inhibits which, the first developer's fog, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds.

### agfacolor-optima-ii-100-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data PF, 1st edition (September 1998). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.0 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 133. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfacolor-optima-ii-200-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data PF, 1st edition (September 1998). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.5 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 225. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfacolor-optima-ii-400-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data PF, 1st edition (September 1998). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.5 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 726. This chart's exposure axis starts a quarter of a unit further left than its neighbours'; read off its own grid. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfacolor-portrait-160-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data F-PF-E4 (August 2004). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 3.5 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 178. The two charts disagree about D-min by up to 0.11 (the tone chart is denser). Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfacolor-ultra-50-style

Developer: c41-standard. Unofficial approximation, made from Agfa's Technical Data PF, 1st edition (September 1998). From the sheet: characteristic curves, spectral sensitivities, dye density, one MTF curve for the whole film and granularity 4.3 (a visual reading through all layers). The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 166. The two charts disagree about D-min by up to 0.18 (the tone chart is denser). Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The halation layer's strength is assumed.

### agfapan-apx-100-style

Developer: refinal-standard (preferred), rodinal-1-25 or rodinal-1-50 (6, 8 and 17 min at 20 °C in a small tank). Unofficial approximation, made from Agfa's sheet of August 1995. From the sheet: one tone curve, spectral sensitivity, MTF, granularity 9 (Refinal), the gamma-time curves and an exposure index per developer. The sheet doesn't say how the tone curve was developed; it is taken as Refinal at its normal time. Other times and Rodinal have its shape, with the density above fog scaled to the gamma-time chart, at the speed of the exposure index. Later Agfa sheets print some of APX 100's charts for APX 25 and 400, so they are not used. Assumed: grain sizes, layer thickness and antihalation.

### agfapan-apx-200-s-style

Developer: refinal-standard (7 min). Unofficial approximation, made from Agfa's sheet F-APX200S-DE1 (July 2001). From the sheet: one tone curve, spectral sensitivity (to 780 nm), MTF, granularity 11 and the 100 µm polyester base. The curve's time is not named; the German text and the granularity have 7 min, the English text 9. Placed at ISO 200; by the sheet's own scale it would be 138. Assumed: grain sizes and antihalation.

### agfapan-apx-25-style

Developer: refinal-standard (preferred), rodinal-1-25 or rodinal-1-50 (6, 6 and 10 min at 20 °C in a small tank). Unofficial approximation, made from Agfa's sheet of August 1995. From the sheet: one tone curve, spectral sensitivity, MTF, granularity 7 (Refinal), the gamma-time curves and an exposure index per developer. The sheet doesn't say how the tone curve was developed; it is taken as Refinal at its normal time. Other times and Rodinal have its shape, with the density above fog scaled to the gamma-time chart, at the speed of the exposure index. Later Agfa sheets print some of APX 100's charts for APX 25 and 400, so they are not used. Assumed: grain sizes, layer thickness and antihalation.

### agfapan-apx-400-style

Developer: refinal-standard (preferred), rodinal-1-25 or rodinal-1-50 (6, 7 and 11 min at 20 °C in a small tank). Unofficial approximation, made from Agfa's sheet of August 1995. From the sheet: one tone curve, spectral sensitivity, MTF, granularity 14 (Refinal), the gamma-time curves and an exposure index per developer. The sheet doesn't say how the tone curve was developed; it is taken as Refinal at its normal time. Other times and Rodinal have its shape, with the density above fog scaled to the gamma-time chart, at the speed of the exposure index. Later Agfa sheets print some of APX 100's charts for APX 25 and 400, so they are not used. Assumed: grain sizes, layer thickness and antihalation.

### astia-100f-style

Follows Fujifilm's datasheet AF3-149E (2003), whose charts are drawn as vectors: tone curves, dyes, spectral sensitivities, MTF and the RMS granularity of 7, which is read at a gross density of 1.0. Its dyes and MTF set the look; which layer inhibits which, grain sizes, layer thicknesses and the yellow filter are assumptions, as for the other slides.

### autochrome-style

Developer: bw-reversal. Output: scan-neutral. An illustration of the Lumières' plate (sold from 1907), partly from measurements. Measured: the colours of the dyed starch grains, on an unfaded plate, by B. Lavédrine and J.-P. Gandolfo; traced from fig. 5a of I. Ciortan, Y. Arteaga and G. Trumpy, "Silver/dyes decoupling and colour restoration of autochromes using multispectral imaging", Eur. Phys. J. Plus 140, 384 (2025), https://doi.org/10.1140/epjp/s13360-025-06284-2, under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). From the literature: the shares of the colours (32% orange, 41% green, 27% violet, http://www.autochromes.fr/english/def.html), 4 million grains per square inch (Wikipedia), a grain size of 15 µm (sources give 5 to 20), and the speed: 1 second at f/8 in full summer sun (Camera Work, 1908), which is ISO 0.25 with the yellow filter on. Assumed: how the emulsion sees colour and what the yellow filter holds back, chosen together so that a grey is the same behind every colour; the tone curve, the maximum density and the silver grains. A real plate is very dark; here the clear plate is shown as white. Fading, scratches and the green spots of damp plates are not simulated.

### cinestill-800t-style

Developer: c41-standard. Unofficial approximation. There is no datasheet with curves for it. It is widely described as Vision3 500T without its remjet backing, so that is what this is: vision3-500t-style with no antihalation, rated at ISO 800. Light then comes back from the base and gives bright lights their red glow, whose strength is the model's estimate. In real C-41 this film gets more contrast and shifted colours; there are no measurements of that here, so the tones are the ones Kodak published for ECN-2. It is balanced for 3200 K lamps: daylight turns blue; Daylight on tungsten film, under White balance, corrects that. Everything else as in vision3-500t-style.

### crystal-archive-style

Developer: ra4-standard, or ra4-reversal to print slides. Unofficial approximation, made from Fujifilm's bulletin AF3-198E (2012). From the bulletin: the spectrum of each dye and the relative spectral sensitivities. It has no characteristic curves, so the contrast and the blacks are Endura Premier's: this paper differs in its colours, not in its tones. The sensitivity chart doesn't say whether it is linear or logarithmic; logarithmic is assumed, as in Fujifilm's film bulletins. Also assumed: the paper's absolute speed, a neutral paper white, grain sizes and dye clouds, layer thickness, sharpness (the sheet has no MTF), and everything beyond the charts. The grains are parameters of the model, not the paper's own crystals.

### cyanotype-paper

Developer: cyanotype-wash. Output: print-cyanotype, with a B&W film. An illustration of the process, not a measured plate or paper: there is no datasheet. Iron salts brushed on paper (1842): light turns them into Prussian blue. The process is mostly sensitive to ultraviolet, which a camera doesn't record and the simulation leaves out below 380 nm, so its sensitivity here is only the violet and blue end. Assumed: the spectrum of the blue (an absorption band around 690 nm), its greatest density and the exact tone curve. Contrast comes from the negative (contrast under Development). The paper's texture is not simulated.

### daguerreotype-plate

Developer: daguerreotype-mercury. Output: scan-neutral. An illustration of the process, not a measured plate or paper: there is no datasheet. A silvered copper plate made sensitive with iodine and bromine vapour (1840s). The picture is a positive straight from the camera: pale amalgam on a mirror that reflects something dark. The original is mirror-reversed; this is not. It sees only violet and blue: skies turn white, red and green go dark. The speed (ISO 0.05) is from the literature. Assumed: the contrast, the colours, the size of the particles and the exact sensitivity. The plate is so slow that a real one needs seconds to minutes in the sun; motion and the loss of speed in long exposures are not simulated.

### delta-3200-style

Developer: ilfotec-ddx-standard (preferred; 9½ min, published for 7 to 16) or microphen-standard (7 to 16 min). Unofficial approximation, made from Harman technology's sheet of June 2025. From the sheet: the tone curves and the spectral sensitivity (a spectrogram, with its 2856 K lamp divided out; its scale is taken as log10). The exposures on the sheet are relative. Its ISO speed is 1000 (in ID-11), which is assumed for the normal time here too; the film is metered at 3200, as on the box, so shadows get little light. The sheet has no granularity and no MTF: granularity 18 is assumed (a figure often quoted for T-MAX P3200), and the sharpness is the model's own estimate. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### double-x-style

Developer: d96-standard (6½ min at 21 °C, published for 4 to 12). A motion picture film. Unofficial approximation, made from Kodak's datasheet H-1-5222 (2015). From the datasheet: the tone curves, base and fog, spectral sensitivity, MTF and granularity 14. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. With 'match published curves' on, the development time follows the published curves.

### ektachrome-100d-style

Developer: e6-standard. Unofficial approximation, made from Kodak's sheet H-1-5285 (2000). An older film than ektachrome-e100-style. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (20, 12 and 26 for each of the red, green and blue readings, off the granularity chart where each curve is at 1.0). The tone curves are those of the granularity chart, because only that one has a scale in lux-seconds. The sheet cuts the blue curve off at 3.4 while it still rises; that it ends at 3.8 is assumed. The DIR couplers' strength comes from the edge effect in the MTF curves; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### ektachrome-64t-style

Developer: e6-standard. For 3200 K lamps: daylight turns blue; Daylight on tungsten film, under White balance, corrects that. It is more than for the other lamplight films, because the sheet's own curves are a little blue. Unofficial approximation, made from Kodak's sheet H-1-7280 (2005), a Super 8 film. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (16.5, 14.6 and 31 for each of the red, green and blue readings, off the granularity chart where each curve is at 1.0). The DIR couplers' strength comes from the edge effect in the MTF curves; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### ektachrome-e100-style

Developer: e6-standard. Unofficial approximation, made from Kodak's sheet for Ektachrome 100D 5294/7294, the cine version of the film sold as E100 since 2018. That the two are the same emulsion is assumed. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (20, 15 and 30 for each of the red, green and blue readings, off the granularity chart where each curve is at 1.0). The tone chart stops before the curves are flat, so clear film is a little darker here (0.2) than it probably is. The DIR couplers' strength comes from the edge effect in the MTF curves; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### ektar-100-style

Developer: c41-standard. Unofficial approximation, made from Kodak's datasheet E-4046 (2016). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity follows the print grain index relative to Portra 400, whose own value (9) is assumed. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### endura-premier-style

Developer: ra4-standard, or ra4-reversal to print slides. Unofficial approximation, made from Kodak Alaris's datasheet E-4070 (2017). From the datasheet: characteristic curves, the spectrum of each dye and the spectral sensitivities, all as reflection densities. The sheet doesn't say at which density the sensitivities were read; 1.0 above D-min is assumed. Also assumed: a neutral paper white, grain sizes and dye clouds, layer thickness, sharpness (the sheet has no MTF), and everything beyond the charts. The grains are parameters of the model, not the paper's own crystals.

### experimental-aerochrome-blue

Developer: e6-standard. An experiment, not a film that exists. aerochrome-style with its dyes exchanged: the infrared-sensitive layer forms yellow, the green-sensitive one magenta and the red-sensitive one cyan. So infrared shows as blue, and red and green as themselves. The infrared-sensitive layer is made about a stop faster, for neutral greys.

### experimental-ektachrome-black-layer

Developer: e6-standard. An experiment, not a film that exists. ektachrome-e100-style with 70% of its dye, and a fourth layer below the others that sees green and red light and forms a black dye. Assumed: the grains of the red-sensitive layer, a maximum density of 1.2, a black mixed from Ektachrome's own three dyes.

### experimental-ektachrome-bw

Developer: e6-standard. An experiment, not a film that exists. ektachrome-e100-style in which every layer forms the same black dye, as in chromogenic B&W negative film. Tones, sensitivities, grains and couplers are Ektachrome's. Chosen: the red-, green- and blue-sensitive layers make 30, 50 and 20% of the density. The scan is neutral; a real black dye would have a slight colour.

### experimental-ektar-strong-couplers

Developer: c41-standard. An experiment, not a film that exists. ektar-100-style with the DIR couplers between its layers four times as strong, reaching 60 µm instead of 30. Each layer keeps its density at mid-grey.

### experimental-kodachrome-bw

Developer: k14-bw. An experiment, not a film that exists. kodachrome-64-style with a silver image. Tones, sensitivities and grains are Kodachrome's. Chosen: the red-, green- and blue-sensitive layers make 50, 30 and 20% of the density, which darkens skies. There are no dye clouds, so it is sharper than the B&W Ektachrome.

### experimental-masked-kodachrome

Developer: c41-cross-process or k14-standard. An experiment, not a film that exists. kodachrome-64-style with what only colour negative film has. Masking couplers: yellow in the green-sensitive layer and reddish in the red-sensitive one, exactly as strong as the unwanted blue and green absorption of the film's own magenta and cyan dyes. DIR couplers: portra-400-style's strengths, added to the film's own inhibition. Each layer keeps its speed at mid-grey in K-14. Assumed: where each mask's absorption ends (500 and 590 nm), and that Portra's couplers act as strongly here.

### experimental-ortho-colour

Developer: c41-standard. An experiment, not a film that exists. portra-400-style without any sensitivity to red: the layer that forms cyan dye records green light too, at a speed that keeps greys grey. Reds go dark, and what is left is a picture between yellow and blue, like two-colour film.

### experimental-portra-giant-grain

Developer: c41-standard. An experiment, not a film that exists. portra-400-style with grains and dye clouds of four times the diameter, and a sixteenth of the number. Each grain needs as many photons as before, so speed and tones stay.

### experimental-portra-no-antihalation

Developer: c41-standard. An experiment, not a film that exists. portra-400-style with nothing that stops light at the base: bright lights glow red, as in CineStill 800T, but on daylight film.

### experimental-redscale-gold

Developer: c41-standard. gold-200-style loaded back to front, as people really do: light comes through the base, and meets the red-sensitive layer first and the blue-sensitive one last, behind the yellow filter and the masking couplers. Green light and blue light arrive weakened, so whites turn yellow and orange. How much depends on the assumed filter and absorption: real redscale is often described as redder. More exposure gives a lighter yellow. The base's own colour and the back of the film are left out.

### experimental-split-tone-slide

Developer: e6-standard. An experiment, not a film that exists. Two panchromatic layers with the grains of ektachrome-e100-style's green-sensitive layer. The fast one forms a blue dye and the other, two stops slower, a brown one, so the blue is left in the shadows only. The dyes are mixtures of Ektachrome's, chosen by eye.

### experimental-swapped-dyes

Developer: c41-standard. An experiment, not a film that exists. portra-400-style, but each layer forms the dye of the next one, as in false-colour infrared film (without the infrared). Greys stay grey; colours change places. Each dye keeps its masking coupler.

### experimental-tri-x-colour

Developer: c41-standard. An experiment, not a film that exists. portra-400-style with the grains of tri-x-400-style in every layer, clumps and all; each layer keeps its speed at mid-grey. Layer order, sensitivities, dyes and couplers are Portra's, the grain and the shape of the tone curve are Tri-X's.

### experimental-two-colour-slide

Developer: e6-standard. An experiment, not a film that exists. ektachrome-e100-style without its blue-sensitive layer. One layer records blue and green light and forms orange dye, the other records red and forms blue-green dye, as in two-colour Technicolor and Cinecolor. The dyes are Ektachrome's magenta and cyan, with its yellow split 60 to 40 between them.

### ferrania-orto-style

Developer: d76-standard (8 min). Unofficial approximation from a private test, not a datasheet: F. Bielser, "Curve caratteristiche e sensibilità spettrali" (26 January 2024). Its axes have no units. The tone chart's 1 to 20 are wedge steps, read as 0.15 log H each; the photographed wedge spectrogram has bands read as 0.3. Step 20 is left out, because three of the four films on the sheet stop there at once at quite different densities. Single readings that jump by about 0.02 are smoothed. Densities on the sheet are above base and fog. The film is placed at its box speed of 50; that agrees with the other two films on the sheet to 0.1 stop. It sees blue and green, to about 575 nm. Base and fog (0.27) are P30's. Assumed: a 2850 K lamp behind the spectrogram, granularity, grain sizes and clumps, sharpness, layer and base thickness, antihalation, the share of fog in base and fog, and everything beyond the charts. The box speed and the name are Ferrania's.

### ferrania-p30-style

Developer: d76-standard (preferred; 8 min) or xtol-standard (5¾ min). Unofficial approximation from two private tests, not a datasheet. (1) Nick Mazur, film test of 2 January 2023: the curve in XTOL at 20 °C with absolute exposures, base and fog 0.27, and a speed of 28 at an average gradient of 0.72. It doesn't name the dilution. (2) F. Bielser, "Curve caratteristiche e sensibilità spettrali" (26 January 2024): the curve in D-76 and the spectral sensitivity. Its axes have no units. The tone chart's 1 to 20 are wedge steps, read as 0.15 log H each; the photographed wedge spectrogram has bands read as 0.3. Step 20 is left out, because three of the four films on the sheet stop there at once at quite different densities. Single readings that jump by about 0.02 are smoothed. Densities on the sheet are above base and fog. Its P30 curve has the shape of the XTOL one, with about 1.3 times the contrast, at the same speed, so it is placed at 28. The box says 80: at that setting the shadows get about 1½ stops less than they need, which is the dark, contrasty look the film is known for. For more shadow detail raise the exposure offset by a stop or more. Ferrania's own guide (v 3.0, February 2020) gives 8 min in D-76 for an exposure index of 50 and 7 min for 80. Assumed: a 2850 K lamp behind the spectrogram, granularity, grain sizes and clumps, sharpness, layer and base thickness, antihalation, the share of fog in base and fog, and everything beyond the charts.

### ferrania-p33-style

Developer: d76-standard (8 min). Unofficial approximation from a private test, not a datasheet: F. Bielser, "Curve caratteristiche e sensibilità spettrali" (26 January 2024). Its axes have no units. The tone chart's 1 to 20 are wedge steps, read as 0.15 log H each; the photographed wedge spectrogram has bands read as 0.3. Step 20 is left out, because three of the four films on the sheet stop there at once at quite different densities. Single readings that jump by about 0.02 are smoothed. Densities on the sheet are above base and fog. The film is placed at its box speed of 160; the sheet itself puts it at about 150 if P30 is 28. Its gradient there is 0.65. Users report 10 min as Ferrania's time for D-76; the test used 8. Base and fog (0.27) are P30's. Assumed: a 2850 K lamp behind the spectrogram, granularity, grain sizes and clumps, sharpness, layer and base thickness, antihalation, the share of fog in base and fog, and everything beyond the charts.

### fomapan-100-style

Developer: microphen-standard (preferred; 6 min, published for 5 to 11) or d76-standard (5 to 11 min). Unofficial approximation, made from Foma's leaflet of 7/02. From the leaflet: speed, contrast and fog per time, MTF, and granularity 13.5 (measured in Microphen). The leaflet's exposures are relative, so the speed comes from its speed-time chart, which is why it is not the box speed. The colour response is less certain: the chart has no numbers on its vertical axis, whose height is assumed to be 2 decades, and the 2850 K lamp it was measured with is divided out. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's. The leaflet's tone curves are the same drawing as Fomapan 400's and don't fit this film's own contrast chart. So only their shape is used, scaled to the contrast, speed and fog that the leaflet gives per time.

### fomapan-200-style

Developer: microphen-standard (5½ min, published for 4 to 8). Unofficial approximation, made from Foma's leaflet of 7/02. From the leaflet: the tone curves, MTF, and granularity 14 (measured in Microphen). The leaflet's exposures are relative, so the speed comes from its speed-time chart, which is why it is not the box speed. The colour response is less certain: the chart has no numbers on its vertical axis, whose height is assumed to be 2 decades, and the 2850 K lamp it was measured with is divided out. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### fomapan-400-style

Developer: microphen-standard (preferred; 8½ min, published for 7 to 11) or d76-standard (5 to 11 min). Unofficial approximation, made from Foma's leaflet of 7/02. From the leaflet: the tone curves, MTF, and granularity 17.5 (measured in Microphen). The leaflet's exposures are relative, so the speed comes from its speed-time chart, which is why it is not the box speed. The colour response is less certain: the chart has no numbers on its vertical axis, whose height is assumed to be 2 decades, and the lamp (not named; 2850 K as for the other Fomapans) is divided out. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's. The curves for d76-standard are rebuilt: the shape of the preferred developer's curves, scaled to the leaflet's contrast, speed and fog for it.

### fp4-plus-style

Follows Harman's technical information of November 2018: the tone curve for ILFOTEC HC 1+31, 8 min at 20 °C, and the spectrogram, whose 2850 K light is divided out. The charts are small pictures, so the curves are a little rough. Exposures on the sheet are relative; they are placed so that the film has ISO 125. The sheet has no granularity and no MTF: RMS 10 is taken from Kodak's Plus-X, a cubic film of the same speed, and sharpness is derived from the layer.

### fujichrome-100ix-style

Developer: e6-standard. Unofficial approximation, made from Fujifilm's Japanese data sheet 163Ai079A (January 1997), a slide film for APS. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (10, taken as a visual reading through all layers, 1.0 above D-min). The charts are scans, traced by points set by hand and moved onto the ink. By its own curves the film is ISO 97. The base is polyethylene naphthalate (PEN), as on the sheet; its 90 µm are assumed. The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no figures for long exposures and no curves for pushed film, so pushing is the model's own.

### fujicolor-100-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's Japanese bulletin 013AR0317A (August 2007), for the film sold in Japan. From the sheet: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, reciprocity, and the RMS granularity of 4, taken as a visual reading through all layers. The exposures are taken as relative and the film is placed at its box speed, as for superia-1600-style. By the sheet's own scale it would be ISO 157. Fujicolor Industrial 100 is widely said to be the same film in another box; no statement by Fujifilm was found, and some reviewers doubt it. The sheet shows three colour-sensitive layers, no fourth one. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, grain sizes, and everything beyond the charts.

### generic-bw-pan-400

Developer: bw-standard. Illustrative starter values. Not calibrated to any real stock. Grain populations fitted with the calibration harness (filmsim calibrate) to a straight curve: the film measures about ISO 400, a local gradient of 0.63–0.69 from 1.5 stops under to 6 stops over mid-grey (average gradient 0.59 from the speed point, which includes the toe) and diffuse RMS granularity about 17 (48 µm aperture, net D 1.0). Three populations with overlapping speeds (quantum efficiency) hand over to one another, so the gradient has no sag: in the model a grain's sensitivity comes only from its size and efficiency. The emulsion is tabular (T-grain): speed follows a grain's projected area, its silver its volume, so the thin fast grains (1.14 µm across, 0.06 µm thick) are fast but add little density each. A tenth of the grains sit in clumps 2.5 µm wide. The targets are plausible, not measured.

### generic-colour-neg-400

Developer: c41-standard. Illustrative starter values. Not calibrated to any real stock. Grain populations fitted with the calibration harness (filmsim calibrate) to straight curves with the couplers on: the film measures about ISO 400, channel gradients 0.54 / 0.58 / 0.63 (R / G / B) and RMS granularity about 9 (48 µm aperture, net D 1.0). The magenta and cyan dyes also absorb some blue and green, as real dyes do, and the masking couplers are set to cancel that. The targets are plausible, not measured.

### generic-colour-reversal-100

Developer: e6-standard. Illustrative starter values. Not calibrated to any real stock. About ISO 100, with ordinary slide contrast. No published film.

### generic-debias-100

Developer: c41-standard. Not a real film and not possible as one. Made by `tools/make_debias_stocks.py` to give back the RAW's colours and tones with a fine-grained negative's grain. Sensitivities are solved from the CIE observer; the dyes each stop one third of the spectrum; the grains are fitted until the neutral scan returns the light that came in, with a gradient of 0.6. The matrix in the scan profile acts on light and separates the layers. The granularity of 5 is chosen, near Ektar 100's.

### generic-debias-slide-100

Developer: e6-standard. As generic-debias-100, with a gradient of 1 instead of a slide film's usual 1.5 to 2, so that the slide itself has the tones of the scene. The granularity of 8 is chosen, near that of ordinary ISO 100 slide films.

### generic-pan-debias-100

Developer: any B&W negative developer (fitted in d76-standard). Not a real film. Its sensitivity is the eye's, so it records the luminance of the RAW. The grains are fitted as for generic-debias-100. The granularity of 7.5 is chosen, near Acros 100's.

### generic-ra4-paper

Developer: ra4-standard. Illustrative starter values. Not calibrated to any real stock. Silver-chloride emulsions: the red and green layers have little native blue response, so no yellow filter is needed. The cyan dye density is read from curves/generic-cyan-dye.csv.

### generic-vc-bw-paper

Developer: bw-paper-standard. Illustrative starter values. Not calibrated to any real stock. One mixed emulsion layer, two populations: a blue-only, narrow-spread population (high contrast) and a green-sensitised, wide-spread population (low contrast). Contrast is chosen by enlarger filtration (yellow = soft, magenta = hard).

### gold-200-style

Developer: c41-standard. Unofficial approximation, made from Kodak's datasheet E-7022 (2016). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities. Granularity follows the print grain index relative to Portra 400, whose own value (9) is assumed. The DIR couplers' strength comes from Portra 400's sheet; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. The sheet has no MTF chart, so sharpness is the model's own estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### hie-style

Developer: d76-standard (preferred; 8½ min) or hc110-standard (5 min). Unofficial approximation, made from Kodak's publication F-13 (1999). From the sheet: the tone curves, the sensitivity to 930 nm, MTF, granularity 18, and the exposure index of 50 behind a No. 25 filter, which sets the speed. No antihalation layer: the light that comes back is set so that the MTF starts at 80%, as in the chart. Assumed: the toe below the chart, base density, grain sizes and clumps. Infrared is estimated from the colours of the picture.

### hp5-plus-style

Developer: ilfotec-hc-standard (6½ min). Unofficial approximation, made from Harman technology's sheet of November 2018. From the sheet: one tone curve and the spectral sensitivity (a spectrogram, with its 2850 K lamp divided out; its scale is taken as log10). The exposures on the sheet are relative, so the film is placed at its box speed of ISO 400. The sheet has no granularity and no MTF: granularity 17 is assumed, as Kodak gives for Tri-X, and the sharpness is the model's own estimate. How the first density divides into base and fog is assumed too. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. With 'match published curves' on, the normal time follows the published curve; other times and developers are the model's.

### impossible-no-yellow-filter

Developer: c41-standard. Green and red layers also record blue light.

### kentmere-pan-100-style

Developer: d76-standard (preferred, 9 min), ilfotec-ddx-standard (10½), ilfotec-hc-standard (6½) or microphen-standard (8½). Unofficial approximation: Harman publishes no charts for this film. From Harman's technical information (B26, February 2026): the speed (measured in ID-11, which has D-76's formula and the same times), the developing times, long exposures and the 125 µm base. The tone curve is hp5-plus-style's, brought to the gradient that the ISO speed is defined for (0.615: 0.8 more density for 1.3 more log H). Every developer has the same curve at its own time. Rollei RPX 100 is reported to be the same film, and nearly all of its times for Ilford's developers are the same. From [Maco's sheet for it](https://www.macodirect.de/media/pdf/50/e5/6f/RPX100_Datenblatt_e.pdf) (R210401, 2021): granularity 7 and the spectral sensitivity. That chart has one point every 50 nm. Straight lines between them would make a No. 25 filter cost 11 times the light, where the sheet says 5, so the red sensitivity is held up to 635 nm. Base and fog of 0.30 is from users' measurements in D-76 (0.28 to 0.32, Photrio). Assumed as for hp5-plus-style: sharpness, everything beyond the chart, grain sizes and clumps, antihalation, and 0.06 of fog in base and fog.

### kentmere-pan-200-style

Developer: d76-standard (preferred, 7½ min), ilfotec-ddx-standard (9), ilfotec-hc-standard (6) or microphen-standard (5½). Unofficial approximation: Harman publishes no charts for this film. From Harman's technical information (March 2025): the speed (measured in ID-11, which has D-76's formula and the same times), the developing times, long exposures and the 125 µm base. The tone curve is hp5-plus-style's, with a gradient of 0.68, as the sheet promises "mid-high" contrast. Every developer has the same curve at its own time. The spectral sensitivity is the mean of those of kentmere-pan-100-style and kentmere-pan-400-style, and granularity 10 lies between theirs. Base and fog of 0.22 is assumed, because the sheet speaks of a low density base. Assumed as for hp5-plus-style: sharpness, everything beyond the chart, grain sizes and clumps, antihalation, and 0.06 of fog in base and fog.

### kentmere-pan-400-style

Developer: d76-standard (preferred, 9½ min), ilfotec-ddx-standard (11½), ilfotec-hc-standard (8) or microphen-standard (8). Unofficial approximation: Harman publishes no charts for this film. From Harman's technical information (B26, February 2026): the speed (measured in ID-11, which has D-76's formula and the same times), the developing times, long exposures and the 125 µm base. The tone curve is hp5-plus-style's, brought to the gradient that the ISO speed is defined for (0.615: 0.8 more density for 1.3 more log H). Every developer has the same curve at its own time. Rollei RPX 400 is reported to be the same film, and nearly all of its times for Ilford's developers are the same. From [Maco's sheet for it](https://www.macodirect.de/media/pdf/70/23/22/RPX400_Datenblatt_e.pdf) (R210401, 2021): granularity 14 and the spectral sensitivity. That chart has one point every 50 nm. Straight lines between them would make a No. 25 filter cost 11 times the light, where the sheet says 5, so the red sensitivity is held up to 635 nm. Base and fog of 0.31 is from users' measurements in D-76 (0.28 to 0.34, Photrio). Assumed as for hp5-plus-style: sharpness, everything beyond the chart, grain sizes and clumps, antihalation, and 0.06 of fog in base and fog.

### kentmere-vc-select-style

Developer: bw-paper-standard. Unofficial approximation. Harman's technical information of February 2022 has speeds, filter settings and the base (245 µm), but no charts. [The one of March 2009](http://www.fotofachversand.at/pdfs/Datenblatt_KENTMERE_VC_SELECT_technical_data_sheet.pdf) has the same speeds and settings, and charts too: the tone curves with filters 00 to 5 and the spectral sensitivity. The exposures have no numbers; 0.2 for a large tick gives the ISO ranges that the sheet lists (within 8). Made like multigrade-iv-rc-style, with the filter strengths found there. The sensitivity curve is taken to be for a density of 0.6. The finished paper is within 0.1 D of every curve. Assumed: paper white, a neutral black, grain sizes, layer thickness, sharpness, and the paper's absolute speed (the exposure is always set for the negative, so it doesn't show).

### kodachrome-200-style

Developer: k14-standard. Unofficial approximation, made from Kodak's datasheet E-55 (2009). From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (16, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too, for 3200 K light. This film has no couplers of its own; the edge effect stands for what development itself releases. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### kodachrome-25-style

Developer: k14-standard. Unofficial approximation, made from Kodak's datasheet E-55 (2009). From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (9, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too, for 3200 K light. This film has no couplers of its own; the edge effect stands for what development itself releases. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### kodachrome-64-style

Developer: k14-standard. Unofficial approximation, made from Kodak's datasheet E-55 (2009). From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (10, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Which mix of the dyes looks grey is from the sheet too, for 3200 K light. This film has no couplers of its own; the edge effect stands for what development itself releases. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### kodak-2234-style

Developer: d96-standard (8 min at 21 °C, published for 4 to 12). A film for making duplicate negatives from master positives, here loaded in a camera. Unofficial approximation, made from Kodak's datasheet H-1-2234 (March 2026). From the datasheet: the tone curves, the grey base, spectral sensitivity, MTF and granularity 4.0 (off its chart, at 1.0 above base and fog). The sheet gives no speed and no normal time. 8 min is the middle one of its curves, with a gamma of 0.65. The curves are for tungsten light; its own two charts agree at 3200 K, and the difference to daylight follows from the spectral sensitivity: 0.23 in log exposure, which makes the film ISO 4. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer thickness, antihalation.

### kodak-2366-style

Developer: d96-standard (6½ min at 21 °C, published for 4 to 12). A film for making master positives from B&W negatives, here loaded in a camera, where it gives a negative like any other film. It sees only blue and some blue-green: skies turn white, red and yellow things black. Unofficial approximation, made from Kodak's datasheet H-1-2366 (March 2026). From the datasheet: the tone curves, base and fog, spectral sensitivity, MTF and granularity 9. The sheet gives no speed and no normal time, only a gamma of 1.2 to 1.6; 6½ min is the middle one of its curves, with a gamma of 1.4. The curves are for tungsten light; its own two charts agree at 2850 K, and the difference to daylight follows from the spectral sensitivity: 0.48 in log exposure, which makes the film about ISO 2. People who use it in a camera often rate it at ISO 6; for that, set the exposure to −1.6 EV. The curves start a little above base and fog (0.05, given as numbers); the toe below that is continued down to it. Assumed: everything beyond the charts (so also the maximum density and ultraviolet), grain sizes and clumps, layer thickness, and how much the yellow dye in the emulsion does against halation.

### lomochrome-purple-style

Developer: c41-standard. Unofficial reconstruction: Lomography publishes neither curves nor how the film works. It is superia-xtra-400-style with the dyes of the blue- and green-sensitive layers exchanged, without the yellow filter and the orange mask. How much each layer also sees of the other colours, and the strength of the couplers, are fitted to a ColorChecker in Lomography's own picture on the film, after its grey patches had set the tones: blue turns green, green purple, yellow pink and magenta yellow, while red, cyan and greys stay. It was then moved by eye towards a landscape scan from the film: pinker and stronger purples, greens nearer turquoise, and a scan profile that makes colours 1.5 times stronger without changing greys. The average difference from the chart is 10% of full scale. Both pictures have unknown light and scanning, so the colours are close, not measured. A blue sky is turquoise at ISO 400, pale with a stop more light and nearly white with two. Everything else is borrowed or assumed: tone curves, grain and sharpness are Superia's, and the base's tint is only a description put into numbers. People expose it at ISO 100 to 400 for paler or stronger colours.

### multigrade-iv-rc-style

Developer: bw-paper-standard. Unofficial approximation, made from Ilford's fact sheet of December 2001. From the sheet: the tone curves with filters 00 to 5, and the spectral sensitivities at three densities. The contrast is set by the enlarger's contrast filter. As in Ilford's description, emulsions are mixed that are about equally sensitive to blue light but not to green (Ilford has three; the model needs four for even tones). How they differ, and how strong each filter is, was fitted to the sheet's curves. Assumed: paper white, a neutral black, grain sizes, layer thickness, sharpness, and the paper's absolute speed (the exposure is always set for the negative, so it doesn't show). The grains are parameters of the model, not the paper's own crystals.

### natura-1600-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's Japanese bulletin 013AR313B (April 2006). From the sheet: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, reciprocity, and the RMS granularity of 7, taken as a visual reading through all layers. The exposures are taken as relative and the film is placed at its box speed, as for superia-1600-style. The two charts disagree about D-min by up to 0.28, in green, as for superia-1600-style. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, grain sizes, and everything beyond the charts.

### neopan-1600-style

Developer: d76-standard (7½ min, published for 4 to 7½). Unofficial approximation, made from Fujifilm's data sheet AF3-608E, a scan. From the sheet: the tone curves in D-76, base and fog, and the spectral sensitivity (a spectrogram, with its 5400 K light divided out). By the usual criterion the film is slower than the 1600 on the box, which is an exposure index: shadows get little light. The sheet has no granularity and no MTF: granularity 18 is assumed, as for delta-3200-style, and the sharpness is the model's own estimate. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. With 'match published curves' on, the development time follows the published curves.

### neopan-400-style

Developer: d76-standard (7½ min, published for 7½ to 12). Unofficial approximation, made from Fujifilm's data sheet AF3-706E, a scan. From the sheet: the tone curves for 35 mm film in D-76, base and fog, and the spectral sensitivity (a spectrogram, with its 5400 K light divided out). The sheet has no granularity and no MTF: granularity 17 is assumed, as Kodak gives for Tri-X 400, and the sharpness is the model's own estimate. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. With 'match published curves' on, the development time follows the published curves.

### neopan-ortho-style

Developer: d76-standard (12 min, published for 8 to 13). Unofficial approximation, made from Fujifilm's Japanese data sheet 163Ai073A (January 1995), a scan, for sheet film. From the sheet: tone curves in Artdol 1+2, base and fog, the average gradient against time in D-76, the spectral sensitivity (a spectrogram, with its 3200 K light divided out) and the base (0.175 mm PET). The sheet has no curves for D-76: they are Artdol's at the same average gradient, and below 0.47 Artdol's lowest one scaled down. After 12 min they give ISO 18, close to the sheet's 20; the light the curves were made with is not named and is taken as daylight. It sees blue and green, to about 565 nm. From the traced spectrogram, the filters SC-48 and SC-52 should cost factors of about 3 and 7 in tungsten light; the sheet has 5.5 and 3.4, probably the wrong way round. No granularity and no MTF: granularity 8 is assumed, as for pan-f-plus-style, and the sharpness is the model's own estimate. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer thickness, antihalation.

### nexia-400-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's Japanese data sheet 013Ai183A (March 2001), an APS film. From the sheet: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, reciprocity, and the RMS granularity of 4, taken as a visual reading through all layers. The exposures are taken as relative and the film is placed at its box speed, as for superia-1600-style. The base is polyethylene naphthalate (PEN), as on the sheet; its 90 µm are assumed. The dye chart's D-min is an even 0.3 above the tone chart's; the tone chart is used. The magnetic layer is not simulated. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, grain sizes, and everything beyond the charts.

### nexia-zoom-master-800-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's Japanese data sheet 013Ai179A (May 2000), an APS film. From the sheet: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, reciprocity, and the RMS granularity of 5, taken as a visual reading through all layers. The exposures are taken as relative and the film is placed at its box speed, as for superia-1600-style. The base is polyethylene naphthalate (PEN), as on the sheet; its 90 µm are assumed. The dye chart's D-min is an even 0.3 above the tone chart's; the tone chart is used. The magnetic layer is not simulated. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, grain sizes, and everything beyond the charts.

### pan-f-plus-style

Developer: ilfotec-hc-standard (4 min). Unofficial approximation, made from Harman technology's sheet of December 2018. From the sheet: one tone curve and the spectral sensitivity (a spectrogram, with its 2850 K lamp divided out; its scale is taken as log10). The exposures on the sheet are relative, so the film is placed at its box speed of ISO 50. The sheet has no granularity and no MTF: granularity 8 is assumed, as Kodak gives for T-Max 100, and the sharpness is the model's own estimate. How the first density divides into base and fog is assumed too. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. With 'match published curves' on, the normal time follows the published curve; other times and developers are the model's.

### paper-negative-multigrade

Developer: bw-paper-standard. Paper cut to size and loaded like a 135 or 120 roll, exposed in the camera instead of film. The scan is made by reflected light; a print is made from that scan, because an enlarger can't shine through paper (contact prints through the paper are not simulated). The paper sees blue and green but no red, and daylight has much blue, so it is steep and holds few stops of scene: lower the input's contrast, or take blue out of the light under White balance. Curves and sensitivities are those of multigrade-iv-rc-style. Assumed: ISO 6, the exposure index that is commonly used, and that a metered mid-grey lands 0.7 above white.

### passthrough

Developer: passthrough-development, though it has no effect. No film simulation. Scanned, the picture comes out as it came in, with only the settings on the Basic tab and the scan's own levels. Printed, the paper gets a perfect negative of the picture, without grain, mask or curve, so the print shows what the paper alone does.

### phoenix-ii-style

Developer: c41-standard. Unofficial approximation, made from Harman's technical information for Phoenix II (July 2025). From the sheet: the spectral sensitivities (its daylight divided out, the scale taken as log10), the speed, long exposures, the 125 µm base, and that the film has no orange mask and its negatives are purplish. It has no tone curves. Those of [the first Phoenix](https://www.harmanphoto.co.uk/amfile/file/download/file/1963/product/2143/) (September 2024) stand in, with 0.75 of their density above D-min and exposures stretched by 1.25, so 0.6 of their slope: Harman says that the second film has a more normal contrast and more latitude, and has labs scan the first with less contrast and colour and the second with more. The amounts are assumed. The base's purple is the first film's D-min. Dyes and MTF are Agfa Vista 200's, a film of the same speed; what Vista's masks cancel of its dyes' unwanted absorption is left in. Halation is as strong as for hie-style, because the sheet says that the film can show it. Granularity 6 (a visual reading through all layers) is assumed. Also assumed, as for the other colour negatives: which layer inhibits which, the yellow filter, how much light each layer absorbs, layer thickness, and the size of grains and dye clouds.

### plus-x-2002-style

Developer: hc110-standard (preferred; 5½ min, published for 5 to 16) or tmax-standard (5 to 11 min at 24 °C). Unofficial approximation, made from Kodak's datasheet F-8 (December 2002). From the datasheet: the tone curves, base and fog, MTF and granularity 10. The sheet has no spectral sensitivity chart, so the colour response is assumed: the standard panchromatic peaks and widths of generic-bw-pan-400. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### polaroid-55-negative-style

The negative of T-55, from the same chart as the print. Both are exposed at once, so the print's place on the exposure scale holds for the negative too. By the usual criterion for negatives that gives it about ISO 20, which agrees with the common advice to give it a stop more than the print. Its resolution is 160 to 180 line pairs/mm on the sheet; RMS 8 is a guess and sharpness is derived from the layer.

### polaroid-55-style

The print of T-55, from Polaroid's data sheet: tone curve at 21 °C, spectral sensitivity, MTF. The exposures, which are relative on the sheet, are placed so that mid-grey at ISO 50 has a density of 0.75. The sheet has no granularity: RMS 8 is a guess. Film format: Polaroid 4×5 (114 × 90 mm).

### polaroid-600-style

Follows Polaroid's data sheet for the T-600 family: tone curves at 21 °C, spectral sensitivities, MTF. The densities are taken for Status A and the exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75, the neutral density the sheet measures sensitivity for. The sheet has no dye spectra and no granularity: the dyes are those of Kodak's Endura paper and RMS 8 is a guess. No couplers and no edge effects. The scan shows the paper's white as white and keeps the tint and the weak black of the print. The MTF only acts with Layer MTF switched on, and it means the real print, so set the film format to Polaroid 600 (79 × 79 mm); on 135 it would be far too soft. The chart ends at 3.1 cycles/mm; the roll-off from there leaves about 5% at 8.5, and the sheet's resolution is 7 to 10.

### polaroid-64t-style

Developer: instant-print. Follows Polaroid's data sheet for T-64 Tungsten: tone curves at 21 °C and spectral sensitivities. For 3200 K lamps: daylight turns blue; Daylight on tungsten film, under White balance, corrects that. The densities are taken for Status A. The exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75. The sheet has no dye spectra, no granularity and no MTF: the dyes are those of Kodak's Endura paper, RMS 8 is a guess and the MTF of the 600 stands in. Film format: Polaroid pack (95 × 73 mm).

### polaroid-664-style

Developer: instant-print. Follows Polaroid's data sheet for Polapan Pro 100 (T-664, also T-54, T-554 and T-804): tone curve at 21 °C, spectral sensitivity, MTF. The exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75. The sheet has no granularity: RMS 8 is a guess. Film format: Polaroid pack (95 × 73 mm).

### polaroid-665-negative-style

Developer: instant-negative. The negative of T-665, from the same chart as the print. Both are exposed at once, so the print's place on the exposure scale holds for the negative too. It is thin at ISO 80; give it a stop more than the print. RMS 8 is a guess and sharpness is derived from the layer. Film format: Polaroid pack (95 × 73 mm).

### polaroid-665-style

Developer: instant-print. The print of T-665 (also T-85), from Polaroid's data sheet: tone curve at 21 °C, spectral sensitivity, MTF. The exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75. The sheet has no granularity: RMS 8 is a guess. Film format: Polaroid pack (95 × 73 mm).

### polaroid-667-style

Follows Polaroid's data sheet for T-667 (also T-87 and Viva 3000): tone curve at 21 °C, spectral sensitivity, MTF. The exposures, which are relative on the sheet, are placed so that mid-grey at ISO 3000 has a density of 0.75. The sheet has no granularity: RMS 12 is a guess. Film format: Polaroid pack (95 × 73 mm).

### polaroid-669-style

Follows Polaroid's data sheet for T-669 (also T-88, T-108, T-559, T-59 and T-809): tone curves at 21 °C and spectral sensitivities. The densities are taken for Status A and the exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75, the neutral density the sheet measures sensitivity for. The sheet has no dye spectra and no granularity: the dyes are those of Kodak's Endura paper and RMS 8 is a guess. No couplers and no edge effects. The scan shows the paper's white as white and keeps the tint and the weak black of the print. It has no MTF chart, so the one of the 600 stands in. The dark tones are magenta because green has the highest density on the sheet. Film format: Polaroid pack (95 × 73 mm).

### polaroid-690-style

Follows Polaroid's data sheet for 690: tone curves for normal development and the action spectra. The densities are taken for Status A and the exposures, which are relative on the sheet, are placed so that mid-grey at the box speed has a density of 0.75, the neutral density the sheet measures sensitivity for. The sheet has no dye spectra and no granularity: the dyes are those of Kodak's Endura paper and RMS 8 is a guess. No couplers and no edge effects. The scan shows the paper's white as white and keeps the tint and the weak black of the print. It has no MTF chart, so the one of the 600 stands in. The dark tones are blue because blue has the lowest density on the sheet. Film format: Polaroid pack (95 × 73 mm).

### portra-160-style

Developer: c41-standard. Unofficial approximation, made from Kodak's datasheet E-4051 (2016). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity follows the print grain index relative to Portra 400, whose own value (9) is assumed. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### portra-400-style

Developer: c41-standard. Unofficial approximation, made from Kodak's datasheet E-4050 (2016). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity follows the print grain index relative to Portra 400, whose own value (9) is assumed. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### portra-800-style

Follows Kodak's datasheet E-4040 (January 2025): tone curves, dyes, orange mask, spectral sensitivities, MTF. Its print grain index makes the grain about 1.35 times as strong as Portra 400's. The granularity of Portra 400 itself, which layer inhibits which, and how the neutral dye spectrum divides into three dyes are assumptions, as for the other Portras. The sheet's curves for a push of 1 and 2 stops are traced in tools/film_data/portra-800.json but not used yet.

### pro-160c-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-175E (2005). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 3, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### pro-160s-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-174E (2005). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 3, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### pro-400h-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's datasheet AF3-176E (2005). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity is the sheet's RMS value (4), taken as a visual reading through all layers. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. The sheet has one MTF curve, used for every layer. The fourth, cyan-sensitive layer has the sheet's sensitivity and forms a light magenta; how dense that gets, its grains, and how strongly it holds back the red-sensitive layer are assumed. As printed, the sheet's tone curves read about ISO 210 by the ISO 5800 rule. Fujifilm draws its tone charts over the same exposures for every film, so the exposures are taken as relative and the film is placed at its box speed. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### pro-800z-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-177E (2005). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 5, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### provia-100f-style

Developer: e6-standard, or c41-cross-process to cross-process it. Unofficial approximation, made from Fujifilm's datasheet AF3-036E (2000). From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (8, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. The sheet's MTF curve starts at 116% and stays there up to 10 cycles/mm; that is taken as the edge effect, which in the model only builds up by about 10 cycles/mm. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### provia-400x-style

Developer: e6-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-0213E (2006). From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (11, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### reala-100-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-967E (2000). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 4, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### rollei-infrared-400-style

Developer: g74c-standard. Unofficial approximation, made from Agfa's sheet for its aerial film Aviphot Pan 400S (January 2006). That this is the same film is inferred, not confirmed: Rollei's sensitivity chart and resolution match it. From Agfa's sheet: tone curves in G 74 c at 30 °C for 20, 42 and 70 s, fog, spectral sensitivity to 820 nm, and MTF. The normal time is 25 s, which gives the contrast of 0.65 that Rollei's developing times aim at; the speed is then ISO 520, as printed. Granularity 11 is Rollei's; Agfa's 14 is for a contrast of 0.90. The finished film is up to 0.05 D off the curve, as its short toe counts more in the fit, for the right speed (ISO 570). Meant for a No. 89B filter. By Agfa's sensitivity chart that filter costs 6.2 stops, but Rollei's sheet says 4: a point against the match. The picture's brightness doesn't depend on it, only the change when the filter is taken off. Rollei's developers are others, so toe and shoulder may differ. Grain sizes and antihalation are assumed, infrared light is estimated from colour.

### rollei-retro-80s-style

Developer: g74c-standard. Unofficial approximation, made from Agfa's sheet for its aerial film Aviphot Pan 80 (March 2004). Wikipedia says that it is the same film; Rollei doesn't. From Agfa's sheet: tone curves in G 74 c at 30 °C for 20, 30, 40 and 70 s, spectral sensitivity to 775 nm, MTF at 20 s, and granularity 9, read off its chart (Rollei says 14). The normal time is the shortest, 20 s: an average gradient of 0.77, still steeper than the 0.65 that Rollei aims at. By these curves the film is ISO 57, so at 80 its shadows are dark. Grain sizes and antihalation are assumed.

### rollei-superpan-200-style

Developer: g74c-standard. Unofficial approximation, made from Agfa's sheet for its aerial film Aviphot Pan 200 (February 2004). Rollei's sensitivity chart and resolution match it. From Agfa's sheet: tone curves in G 74 c at 20 °C, by hand, for 10, 15 and 20 min, spectral sensitivity to 775 nm, and MTF at the lowest contrast. The normal time is 10 min: an average gradient of 0.76, steeper than the 0.65 that Rollei aims at. Exposures are relative, so the film is placed at ISO 200. Granularity 14 is Rollei's; Agfa's chart has 19 at a contrast of 1.20. Grain sizes and antihalation are assumed.

### royal-gold-400-style

Developer: c41-standard. Unofficial approximation, made from Kodak's datasheet E-7007 (2003). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities. Granularity follows the print grain index (39 for 4 × 6 inch prints) relative to Portra 400, whose own value (9) is assumed. The sheet has no MTF chart, so sharpness is the model's own estimate and the DIR couplers' strength comes from Portra 400's sheet. That they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### salt-paper

Developer: salt-print-fix. Output: print-salt, with a B&W film. An illustration of the process, not a measured plate or paper: there is no datasheet. Paper soaked in salt and silver nitrate (1830s), which darkens in the light by itself. The process is mostly sensitive to ultraviolet, which a camera doesn't record and the simulation leaves out below 380 nm, so its sensitivity here is only the violet and blue end. Assumed: the reddish brown of the very fine silver, its greatest density and the exact tone curve. Real salt prints have a very long scale and are made from contrasty negatives; this one is shorter, so that ordinary negatives print well. The paper's texture is not simulated.

### sensia-100-style

Developer: e6-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-091E. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (10, taken as a visual reading through all layers, 1.0 above D-min). The charts are scans, traced by points set by hand and moved onto the ink. The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### sfx-200-style

Developer: d76-standard (10 min, published for ID-11, the same formula). Unofficial approximation, made from Harman technology's sheet of November 2018. From the sheet: one tone curve and the spectral sensitivity (a spectrogram, read without dividing by its lamp, because only then the sheet's filter factors come out). Used behind a No. 89B filter; ISO 200 is the speed without one, the exposure makes up for it. Assumed: granularity 17 as Tri-X, scatter, grain sizes and clumps, antihalation, sensitivity after 770 nm. Infrared is estimated from the colours of the picture.

### superia-100-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-007E (1998). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 4, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The charts are scans, traced by points set by hand and moved onto the ink. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### superia-1600-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-145E (2003). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 7, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### superia-200-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-008E (1998). From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 4, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The charts are scans, traced by points set by hand and moved onto the ink. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### superia-xtra-400-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's datasheet AF3-0217E (2006). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity is the sheet's RMS value (4), taken as a visual reading through all layers. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. The sheet has one MTF curve, used for every layer. As printed, the sheet's tone curves read about ISO 610 by the ISO 5800 rule. Fujifilm draws its tone charts over the same exposures for every film, so the exposures are taken as relative and the film is placed at its box speed. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### superia-xtra-800-style

Developer: c41-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-068E (2000). Its dye chart, printed with a scale of 0 to 3, would make the base twice as dense as its tone chart does, so it is read as 0 to 2, which also agrees with the other Superias. From the bulletin: characteristic curves, mid-scale and D-min spectra, relative spectral sensitivities, one MTF curve for the whole film, and the RMS granularity of 5, taken as a visual reading through all layers. Fujifilm draws its tone charts over the same exposures for every film, so films of ISO 100 and 800 look equally fast on them; the exposures are taken as relative and the film is placed at its box speed. It has a fourth, cyan-sensitive layer, whose sensitivity is on the sheet; how dense its magenta image gets and how strongly it inhibits the red layer are assumed, as for pro-400h-style. The DIR couplers' strength comes from the edge effect in the MTF curve; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### t64-style

Developer: e6-standard. For 3200 K lamps: daylight turns blue; Daylight on tungsten film, under White balance, corrects that. Unofficial approximation, made from Fujifilm's bulletin AF3-178E (2005). From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (7, taken as a visual reading through all layers). The tone chart says it was exposed to daylight, but its three curves lie on top of each other, which a film for lamplight would not do; it is read as 3200 K. Its exposures would make the film ISO 164, so they are moved to the box speed of 64. The film's extra colour-correcting layers have no charts and are left out. The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### tintype-plate

Developer: collodion-iron. Output: scan-neutral. An illustration of the process, not a measured plate or paper: there is no datasheet. Iodised collodion on a black-lacquered iron plate (from the 1850s); on glass with a dark backing it is an ambrotype. The silver is a creamy grey and the lacquer is the black, so the picture is a positive with subdued whites. It sees only violet and blue, to about 530 nm: skies turn white, red and green go dark. The speed (ISO 1) is what the literature gives. Assumed: the contrast, the colours, the size of the grains. Pour marks and plate flaws are not simulated. With the scan's invert set to always it is the negative on glass, and can be printed, for example on salt-paper.

### tmax-100-style

Developer: d76-standard (preferred; 6½ min, published for 6 to 10) or tmax-standard (6 to 12 min at 20 °C). Unofficial approximation, made from Kodak's datasheet F-4016 (2016). From the datasheet: the tone curves, base and fog, spectral sensitivity, MTF and granularity 8. The times for d76-standard are unreadable in the file and were deduced from the sheet's contrast index chart as 6, 7½ and 10 min. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### tmax-400-style

Developer: d76-standard (preferred; 7½ min, published for 6 to 11) or tmax-standard (5 to 9 min at 24 °C). Unofficial approximation, made from Kodak's datasheet F-4043 (2016). From the datasheet: the tone curves, base and fog, spectral sensitivity, MTF and granularity 10. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### tri-x-400-style

Developer: d76-standard (preferred; 7¾ min, published for 6 to 12) or tmax-standard (6 to 11 min). Unofficial approximation, made from Kodak's datasheet F-4017 (2016). From the datasheet: the tone curves, base and fog, spectral sensitivity (380 nm and up), MTF, and granularity 17 (which Kodak measured in HC-110). Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### tri-x-pan-1999-style

Developer: d76-standard (preferred; 9 min, published for 7 to 11) or tmax-standard (5 to 11 min at 24 °C). The version before today's Tri-X 400. Unofficial approximation, made from Kodak's datasheet F-9 (June 1999). From the datasheet: the tone curves, base and fog, spectral sensitivity, MTF and granularity 17. Assumed: everything beyond the charts (so also the maximum density), grain sizes and clumps, layer and base thickness, antihalation. The grains are parameters of the model, not the film's own crystals. The grains are fitted to the preferred developer. With 'match published curves' on, the development time follows the published curves. How the grain changes with time and developer is the model's.

### tri-x-reversal-style

Developer: bw-reversal. Slides in black and white, on cine film. Unofficial approximation, made from Kodak's datasheet H-1-7266 (2003). From the datasheet: the tone curve, spectral sensitivity (1.0 above fog), MTF, and granularity 18, read off its chart at a density of 1.0. Assumed: grain sizes, layer thickness, antihalation, and that the first developer runs evenly (no exhaustion).

### velvia-100-style

Developer: e6-standard, or c41-cross-process to cross-process it. Unofficial approximation, made from Fujifilm's datasheet for RVP100. From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (8, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### velvia-100f-style

Developer: e6-standard. Unofficial approximation, made from Fujifilm's bulletin AF3-148E. From the sheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (8, taken as a visual reading through all layers). The film has extra layers that correct colours (the bulletin calls them the 4th, 5th and 6th); they have no charts and are left out. The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own.

### velvia-50-style

Developer: e6-standard, or c41-cross-process to cross-process it. Unofficial approximation, made from Fujifilm's datasheet AF3-0221E2 (2007). From the datasheet: characteristic curves, the spectrum of each dye, spectral sensitivities, MTF, and the RMS granularity (9, taken as a visual reading through all layers). The DIR couplers' strength comes from the edge effect in the MTF curve; which layer inhibits which is assumed, so colour separation is an estimate. On the sheet green and blue can't be told apart below a density of about 1.5, so they are the same there. Also assumed: a neutral D-min, the first developer's fog, the yellow filter, how much light each layer absorbs, layer thickness, antihalation, the size of grains and dye clouds, and everything beyond the charts. The sheet has no curves for pushed film, so pushing is the model's own. The grains are parameters of the model, not the film's own crystals.

### vision-2242-style

Developer: ecn2-standard. The film that cinema negatives were copied on (also 5242 and 3242), here loaded in a camera. Unofficial approximation, made from Kodak's datasheet H-1-2242 (March 2026). From the datasheet: characteristic curves, each dye's spectrum and the D-min spectrum with its red mask, spectral sensitivities, MTF, and the granularity of each layer (3.7, 2.7 and 3.8 for red, green and blue, off its chart). The film is made for light that has passed an orange negative and the filters of a printer. Without a filter, daylight would expose the blue layer 3.6 stops more and the red layer 2.3 stops less than the green one, says the sheet's sensitivity chart. The preset assumes a filter that makes daylight neutral. To see the film without it, set red to −2.3 EV and blue to +3.6 EV in the white balance: the picture turns deep blue. ISO 1.2 is worked out from the tone curves and doesn't include the light that such a filter takes. The sheet has two charts of the dyes; the second is the one from the sheet of 2254, printed here by mistake, so the first is used. The DIR couplers' strength comes from the edge effect in the MTF curves, which is next to none. Assumed: the order of the layers, which layer inhibits which, antihalation, the yellow filter, how much light each layer absorbs, layer thickness, the size of grains and dye clouds, and everything beyond the charts.

### vision3-200t-style

Developer: ecn2-standard. A motion picture film. Unofficial approximation, made from Kodak's datasheet H-1-5213 (2015). It is balanced for 3200 K lamps, as vision3-500t-style is, so daylight turns blue; Daylight on tungsten film, under White balance, corrects that. From the datasheet: characteristic curves, each dye's spectrum and the D-min spectrum, spectral sensitivities, MTF, and the granularity of each layer, read off its chart where the curve is 1.0 above D-min. The remjet backing is modelled as a very strong antihalation layer. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### vision3-2254-style

Developer: ecn2-standard. The film that digital pictures are written to with a laser, here loaded in a camera. Unofficial approximation, made from Kodak's datasheet H-1-2254 (March 2026). From the datasheet: characteristic curves, each dye's spectrum and the D-min spectrum, spectral sensitivities and MTF. The curves were made with a laser recorder. Kodak says that in white light the toe is much slower, mostly in green, and the contrast higher, but has no curve for that, so this is how the film behaves in a recorder. The exposures of a laser don't give a speed in a camera either: ISO 3.4 is 2242's 1.2 and the 1½ stops that Kodak says this film is faster at most. The sheet's dye curves still have a part of D-min in them, seen by its narrow peak at 530 nm; it is taken out, which leaves about the dyes of 2242, as Kodak says, and then the sheet's mid-grey takes 1.0 of each dye. The granularity is 2242's, which Kodak calls similar. As for vision-2242-style, a filter that makes daylight neutral is assumed; without it blue gets 3.4 stops more and red 2 stops less than green. Also assumed: what is assumed for vision-2242-style.

### vision3-250d-style

Developer: ecn2-standard. A motion picture film. Unofficial approximation, made from Kodak's datasheet H-1-5207 (2016). From the datasheet: characteristic curves, dye and D-min spectra, spectral sensitivities, MTF. Granularity follows the print grain index relative to Portra 400, whose own value (9) is assumed. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### vision3-500t-style

Developer: ecn2-standard. A motion picture film. Unofficial approximation, made from Kodak's datasheet H-1-5219 (2022). It is balanced for 3200 K lamps: a picture in daylight turns blue, as it does without the orange 85 filter. Daylight on tungsten film, under White balance, does about what that filter does. For a picture taken by lamplight, white balance 'none' keeps the lamp's colour, which the film then makes neutral. From the datasheet: characteristic curves, each dye's spectrum and the D-min spectrum, spectral sensitivities, MTF, and the granularity of each layer. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. The remjet backing is modelled as a very strong antihalation layer. Also assumed: the yellow filter, how much light each layer absorbs, layer and base thickness, grain sizes, and everything beyond the charts. The grains are parameters of the model, not the film's own crystals.

### vision3-50d-style

Developer: ecn2-standard. A motion picture film for daylight. Unofficial approximation, made from Kodak's datasheet H-1-5203 (2015). From the datasheet: characteristic curves, each dye's spectrum and the D-min spectrum, spectral sensitivities, MTF, and the granularity of each layer, read off its chart where the curve is 1.0 above D-min. The remjet backing is modelled as a very strong antihalation layer. The DIR couplers' strength comes from the edge effect in the MTF curves; that they run out at a mid-grey, and which layer inhibits which, is assumed, so colour separation is an estimate. Also assumed: the yellow filter, how much light each layer absorbs, layer and base thickness, antihalation, grain sizes, and everything beyond the charts.

### wolfen-dn21-style

Developer: d96-standard (6 min at 21 °C, published for 4½ to 7½). A film for making duplicate negatives, here loaded in a camera. Unofficial approximation, made from Filmotec's TI-DN21 (November 2010). From the sheet: three tone curves in D-96, spectral sensitivity, granularity 9 and an MTF of 0.80 at 30 cycles/mm (both limits). The sheet gives no speed: ISO 13 is the one that shops give. Emulsive lists 16. The film has a layer against halation under the emulsion; its strength is assumed. Assumed: grain sizes and layer thickness.

### wolfen-dp31-style

Developer: d96-standard (6 min at 21 °C; the sheet names no time for its curve, Vorschrift 1182 says 5 to 8). A film for making master positives, here loaded in a camera, where it gives a negative like any other film. Unofficial approximation, made from Filmotec's TI-DP31 (November 2010). From the sheet: the tone curve, spectral sensitivity, granularity 9 and an MTF of 0.70 at 30 cycles/mm (both limits). The sheet gives no speed: ISO 3 is from Emulsive's list of films. The film has a layer against halation under the emulsion; its strength is assumed. Assumed: grain sizes and layer thickness.

### wolfen-nc400-style

Developer: c41-standard. Unofficial approximation, made from InovisCoat's data sheet for Wolfen NC400 (16 September 2024). From the sheet: characteristic curves in C-41 with their D-min, the base (125 µm grey triacetate) and the speed. The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 1280. The sheet has no other charts. Spectral sensitivities, dyes and MTF are those of Agfacolor Optima II 400 (1998): sellers say that NC400 goes back to an Agfa cinema film and is more vibrant than NC500, and of Agfa's older films this one has the same speed and fits the curves' layer speeds best (within 0.13 log H). Base and masks are scaled to NC400's own D-min. So colour separation and sharpness are estimates. Granularity 5.5 (a visual reading through all layers) is assumed, between Optima II 400's 4.5 and the 7 of wolfen-nc500-style, as sellers and reviewers find it finer than NC500. The layers are 19 µm thick together, as in Agfa's films of ISO 400. The rest is assumed as for wolfen-nc500-style. The finished film is up to 0.04 D off the blue curve, in its short toe.

### wolfen-nc500-style

Developer: c41-standard. Unofficial approximation, made from InovisCoat's data sheet for Wolfen NC500 (undated, about 2023). From the sheet: characteristic curves in C-41 with their D-min, the base (125 µm grey triacetate) and the speed. The exposures are taken as relative and the film is placed at its box speed; by the sheet's own scale it would be ISO 990. The sheet has no other charts. Spectral sensitivities, dyes and MTF are those of Agfacolor Portrait 160 (Agfa F-PF-E4, August 2004), because NC500 is reported, not confirmed, to come from an Agfa cinema film; base and masks are scaled to NC500's own D-min. So colour separation and sharpness are estimates. Granularity 7 (a visual reading through all layers) is assumed, as for superia-1600-style, from reviews. The layers are 20 µm thick together, between Agfa's films of ISO 400 (19 µm) and 800 (22 µm). The antihalation strength is assumed to be that of a grey base, as for the B&W films. Also assumed, as for the other colour negatives: which layer inhibits which, how the neutral dye spectrum divides into three dyes, masks that exactly cancel their dye's unwanted absorption, the yellow filter, how much light each layer absorbs, and the size of grains and dye clouds. The blue layer's edge effect comes out stronger than Portrait 160's, because the curves are flat and the developer's exhaustion alone gives that much.

### wolfen-np100-style

Developer: orwo-1183-standard (preferred, 4 min) or d96-standard (6 min), both at 21 °C. Unofficial approximation, made from Filmotec's Datenblatt WOLFEN NP100 (undated, about 2022). From the sheet: the tone curve in D-96, spectral sensitivity, speeds of ISO 64 in D-96 and 100 in 1183, long exposures. RMS granularity 12 and an MTF of 0.80 at 30 cycles/mm are its limits. 1183's curve is made as for wolfen-un54-style. The sensitivity chart is the same as UN54's, the tone curve is a little steeper and the base clearer. The film has a layer against halation under the emulsion; its strength is assumed. Assumed: grain sizes and layer thickness.

### wolfen-p400-style

Developer: d76-standard (6 min at 20 °C; Filmotec's Vorschrift 1102 says 4 to 8). A film for surveillance cameras. Unofficial approximation, made from Filmotec's TI-P400 (November 2010). From the sheet: the tone curve in D-76, spectral sensitivity, granularity 18, the clear 100 µm polyester base, and ISO 250, whatever its name says. The exposures are relative, so the speed puts them in place. The sheet names no layer against halation and the base is clear, so highlights glow; the strength is hie-style's. The two emulsion layers are taken as one. Sharpness is assumed to be like Tri-X's. Assumed: grain sizes and layer thickness.

### wolfen-tf12-style

Developer: d97-standard (5 min at 21 °C, Filmotec's Vorschrift 2182). A film for recording sound tracks, so steep that it is nearly black and white only. Unofficial approximation, made from Filmotec's TI-TF12d (November 2010). From the sheet: the tone curve (for green light of 10 µs), spectral sensitivity and MTF. The sheet calls the film orthochromatic, but its chart goes on to 670 nm; the chart is followed. The sheet gives no speed and no granularity. ISO 50 is from Emulsive's list and from a review on 35mmc; it is taken to put mid-grey at a density of 1.30, which the sheet aims at for digital sound tracks. Granularity 9 is assumed, as for wolfen-dp31-style. The film has a layer against halation under the emulsion; its strength is assumed. Assumed: grain sizes and layer thickness.

### wolfen-un54-reversal-style

Developer: bw-reversal. UN54 as a slide, by Filmotec's Verarbeitungsvorschrift 4185 (first developer 2 to 4 min at 24 °C). From the sheet TI-UN54 (September 2013): the tone curve and spectral sensitivity. It gives no speed for the slide, so ISO 100 is assumed, by the rule for slides (ISO 2240). As the curve gets only 1.9 darker than its base, a tangent takes the place of that rule's point at 2.0. So its blacks are grey, as on the sheet. Granularity 12 and sharpness are the negative's. The Tetenal kit of Vorschrift 4186 has no curve. Assumed: grain sizes, antihalation, and that the first developer runs evenly (no exhaustion).

### wolfen-un54-style

Developer: orwo-1183-standard (preferred, 4 min) or d96-standard (6 min), both at 21 °C; the times are the middle of Filmotec's ranges (3 to 5 and 5 to 8). Unofficial approximation, made from Filmotec's Technische Informationen TI-UN54 (September 2013) and its Verarbeitungsvorschriften 1182 and 1183. From the sheets: the tone curve in D-96 (Vorschrift 1182), spectral sensitivity, the grey 135 µm triacetate base, speeds of ISO 64 in D-96 and 100 in 1183. The exposures are relative, so the speeds put the curve in place; 1183's is D-96's curve moved to ISO 100, as both are for a contrast of 0.65. RMS granularity 12 is the sheet's upper limit. No MTF chart, only at least 0.80 at 30 cycles/mm, which sets the sharpness. The sheet says that D-96 gives finer grain; that is not simulated. Assumed: grain sizes and layer thickness.

## Developments

### bw-paper-standard

Paper developer (such as Ilford Multigrade 1+9, 20 °C, 1 min). Paper is always developed fully; its contrast comes from the filters.

### bw-reversal

B&W film turned into a slide: first developer, bleach, a second exposure and a second developer. tri-x-reversal-style is fitted to Kodak's curve with it, 60 s at 24 °C on the sheet, and agfa-scala-200x-style to Agfa's, for the Scala process, and wolfen-un54-reversal-style to Filmotec's, Vorschrift 4185. Other B&W films can be put through it too; that is the model's own guess, as real recipes differ. Exhaustion is left at 0.

### c41-cross-process

Slide film in the chemistry for colour negatives. The film becomes a negative without an orange mask, as steep as the slide would have been: about three times a normal negative. A scan with set_up_for on auto shows that contrast, and the colours that drift between shadows and highlights; meter carefully, there are few stops of room. The process is c41-standard, which gives the same picture. Where it comes from: the film's own E-6 curves, turned around. Assumed: C-41 develops as far as E-6's first developer, and forms the film's own dyes. No measurements of cross-processed film were found.

### collodion-iron

Iron sulphate developer, poured on while the plate is still wet and stopped after some 15 seconds. For tintype-plate. No measured values.

### cyanotype-wash

Washing in water takes out what light hasn't changed, and the blue deepens as it dries. For cyanotype-paper.

### d76-standard

Kodak D-76, undiluted, 20 °C, for the film's normal time. tri-x-400-style is fitted to Kodak's D-76 curves with this preset. Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. For tri-x-400-style, time 1 stands for 7¾ min in a large tank, so 6, 8, 10 and 12 min are 0.774, 1.032, 1.29 and 1.548. The exhaustion and solvent values are assumptions for a mildly solvent developer, not measurements; they are the same as in bw-standard.

### d96-standard

Kodak D-96 at 21 °C, the usual developer for B&W cine film, for the film's normal time. Filmotec calls it Vorschrift 1182 (A 17). double-x-style is fitted to Kodak's D-96 curves. Time follows the curves published for the film where the stock has them, and the general model otherwise. The exhaustion and solvent values are those of d76-standard.

### d97-standard

Kodak D-97, which is ORWO's A 27 (Vorschrift 2182), at 21 °C, for wolfen-tf12-style. How the developer runs out locally is assumed, as for D-76.

### daguerreotype-mercury

Heated mercury settles on the exposed parts of the plate as a whitish amalgam. For daguerreotype-plate. No measured values.

### e6-standard

Process E-6 (also CR-56 and equivalents), for colour slides: first developer 6 min at 38 °C (time 1), reversal bath, colour developer, bleach, fixer. Time acts on the first developer only; the colour developer always runs to completion. To push one stop set push to 1 and time to 1.33 (8 min), for two stops 2 and 1.92 (11½ min). The exhaustion values are assumptions, the same as in c41-standard.

### ecn2-standard

Kodak's process for motion picture negative film: 3 min of colour developer at 41 °C. Kodak: one stop of push gives less than a third of a stop of real speed, two about a half. The exhaustion values are assumptions, the same as in c41-standard.

### g74c-standard

Agfa G 74 c, for processing machines and aerial film, for the Rollei films made from Agfa's Aviphot sheets: 25 s and 20 s at 30 °C for rollei-infrared-400-style and rollei-retro-80s-style, 10 min at 20 °C for rollei-superpan-200-style. How the developer runs out locally is assumed, as for D-76.

### hc110-standard

Kodak HC-110, dilution B, large tank, 20 °C, for the film's normal time: 5½ min for plus-x-2002-style (time 1). Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### ilfotec-ddx-standard

Ilford ILFOTEC DD-X, 1+4, 20 °C, for the film's normal time: 9½ min for delta-3200-style at EI 3200 (time 1). Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### ilfotec-hc-standard

Ilford ILFOTEC HC, 1+31, 20 °C, for the film's normal time: 6½ min for hp5-plus-style, 8 for fp4-plus-style, 4 for pan-f-plus-style (time 1). Ilford prints a curve for that time only, so other times follow the general model. Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### instant-negative

Polaroid's reagent, for the negatives of T-55 (20 to 25 s) and T-665 (30 s), at 21 °C. It follows the one published curve; other times would follow the general model. Chemistry values are zero, because nothing is published.

### instant-print

Polaroid's reagent, for the prints. What the developed grains don't hold back moves to the paper, so the picture is made of the undeveloped grains and is a positive. Chemistry values are zero, because nothing is published. The curves for cold and hot development on the sheets are not used.

### k14-standard

Process K-14, for Kodachrome: a B&W first developer, then a colour developer for each layer in turn, which brings that layer's dye coupler with it. The picture forms as in E-6: the first developer takes the exposed grains, and everything left becomes dye. So the model is the one of e6-standard. Time acts on the first developer only. Kodak recommended pushing for Kodachrome 200 only (to EI 500 and 800). The exhaustion values are assumptions, the same as in e6-standard.

### microfine-standard

Fujifilm Microfine, small tank, 20 °C, for the film's normal time: 10 min for acros-100-ii-style (time 1). Microfine is a fine-grain developer; how much finer it makes the grain is not known, so it is not modelled. Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### microphen-standard

Ilford Microphen, stock solution, 20 °C, for the film's normal time: 6 min for fomapan-100-style, 5½ for fomapan-200-style, 8½ for fomapan-400-style and 9 for delta-3200-style (time 1). Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### orwo-1183-standard

Filmotec's own fine-grain developer with Phenidone and hydroquinone (ORWO Vorschrift 1183) at 21 °C, for wolfen-un54-style and wolfen-np100-style at their full speed. The sheet has a recipe but no curves, see the films. How the developer runs out locally is assumed, as for D-76.

### passthrough-development

The one to pair with the passthrough film, which isn't developed at all. With a real film it is development without any effect of its own: no exhaustion, no solvent action, and no DIR couplers, so no edge effects and less colour separation.

### ra4-reversal

For printing slides straight onto RA-4 paper, as some do at home: a B&W developer first, then light to fog what is left, then the usual RA-4 colour developer. The paper then gives a positive of what it sees. No sheet covers this: the curves are the paper's own, turned around, and the first developer is taken to develop as far as RA-4 does. Such prints are very contrasty, because a slide is steep and so is the paper.

### ra4-standard

Colour paper: 45 s at 35 °C, always the same. The filters and the exposure do the rest.

### refinal-standard

Agfa Refinal at 20 °C, for the APX films. APX 25, 100 and 400 take 6 min in a small tank, APX 200 S 7 min in a drum. How the developer runs out locally is assumed, as for D-76.

### rodinal-1-25

Agfa Rodinal 1+25 at 20 °C: 6 min for APX 25, 8 for APX 100, 7 for APX 400. The curves are made from Refinal's by contrast and speed, see the films. It has no silver solvent, so the grain is a little coarser than in Refinal; how much is the model's guess.

### rodinal-1-50

Agfa Rodinal 1+50 at 20 °C: 10 min for APX 25, 17 for APX 100, 11 for APX 400. Otherwise like rodinal-1-25.

### salt-print-fix

The picture appears during the exposure itself; it is only fixed and washed. For salt-paper.

### tmax-standard

Kodak T-MAX developer, 1:4, small tank, for the film's normal time. The temperature is the one of each film's curves: 20 °C for tri-x-400-style and tmax-100-style, 24 °C for tmax-400-style, tri-x-pan-1999-style and plus-x-2002-style. Time 1 is the normal time of the film (6, 7½, 5½, 5½ and 5 min). Time follows the curves published for the film where the stock has them (match published curves), and the general model otherwise. The exhaustion and solvent values are assumptions, the same as in bw-standard.

### xtol-standard

Kodak XTOL at 20 °C, for ferrania-p30-style. The development time follows the film's published curve. How the developer runs out locally is assumed, as for D-76. XTOL's finer grain is not simulated.

## Outputs

### print-bw-multigrade

On Multigrade IV RC style paper. The contrast filter sets the contrast: 00 is the softest, 5 the hardest.

### print-cyanotype

Contact print in sunlight on cyanotype-paper. The exposure is set for the negative.

### print-ra4-neutral

On Endura Premier style paper, with the filters that make a mid-grey neutral for the film.

### print-ra4-reversal

A slide printed straight onto Endura Premier style paper, which is processed as a positive. Very contrasty. With a negative it gives a negative print. Use print-ra4-neutral for a softer print, made from a scan of the slide.

### print-salt

Contact print in sunlight on salt-paper. The exposure is set for the negative.
