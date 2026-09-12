// HeyKids! — Design Tokens
// Espejo de heykids-web/src/styles/_variables.scss (fuente de verdad de la
// paleta, basada en el Brandbook oficial) portado a valores JS/TS para
// React Native. El Brandbook no define una paleta oscura explícita — los
// neutros de `Colors.dark` son una adaptación técnica estándar (mismos
// acentos de marca, superficies invertidas), no un dato de marca en sí.

export const BrandColors = {
  primary: '#29c6e8', // celeste/turquesa principal (logo, títulos)
  primaryDark: '#1a8fb0',
  secondary: '#4aa8f0', // azul del gradiente del brandbook
  accentYellow: '#f5b942', // variación de logo (amarillo)
  accentGray: '#6b7280', // variación de logo (gris)
  brandOrange: '#f5a623', // acento CTA
  brandTeal: '#3cbfa8', // acento secundario
};

// Semáforo de riesgo (Risk Engine) — Manifiesto §11 / v1.docx.
export const RiskColors = {
  green: '#2ecc71',
  yellow: '#f5b942',
  red: '#e74c3c',
};

export const Colors = {
  light: {
    text: '#1f2933',
    textMuted: '#6b7280',
    background: '#f8f9fb',
    surface: '#ffffff',
    border: '#e5e7eb',
    tint: BrandColors.primary,
    icon: '#6b7280',
    tabIconDefault: '#6b7280',
    tabIconSelected: BrandColors.primary,
  },
  dark: {
    text: '#f8f9fb',
    textMuted: '#9ba1a6',
    background: '#12181c',
    surface: '#1f2933',
    border: '#2d3748',
    tint: BrandColors.primary,
    icon: '#9ba1a6',
    tabIconDefault: '#9ba1a6',
    tabIconSelected: BrandColors.primary,
  },
};

// Tipografía de marca — Nunito (cargada vía @expo-google-fonts/nunito en
// el layout raíz; los nombres deben coincidir con las claves de useFonts).
export const FontFamily = {
  regular: 'Nunito_400Regular',
  semiBold: 'Nunito_600SemiBold',
  bold: 'Nunito_700Bold',
  extraBold: 'Nunito_800ExtraBold',
};

export const Spacing = {
  xs: 4,
  sm: 8,
  md: 16,
  lg: 24,
  xl: 32,
};

// El logo es circular/orgánico — la UI sigue esa lógica en los radios.
// `xl` coincide con el radio de tarjeta que ya usa heykids-web (AuthForm .card).
export const Radius = {
  sm: 8,
  md: 16,
  lg: 24,
  xl: 32,
  full: 999,
};

export const Breakpoints = {
  mobile: 480,
  tablet: 768,
  desktop: 1024,
};

// Sombras — RN no soporta box-shadow con spread negativo como CSS, así que
// esto es una aproximación visual de los mismos valores que usa Web
// (AuthForm.module.scss), no una conversión exacta.
export const Shadows = {
  // Espejo de `.card { box-shadow: 0 20px 60px -25px rgba(14,26,43,.25) }`
  card: {
    shadowColor: '#0e1a2b',
    shadowOffset: { width: 0, height: 12 },
    shadowOpacity: 0.2,
    shadowRadius: 20,
    elevation: 8,
  },
  // Espejo de `.submitButton { box-shadow: 0 10px 25px -8px rgba(245,166,35,.6) }`
  ctaGlow: {
    shadowColor: BrandColors.brandOrange,
    shadowOffset: { width: 0, height: 8 },
    shadowOpacity: 0.45,
    shadowRadius: 14,
    elevation: 6,
  },
};
