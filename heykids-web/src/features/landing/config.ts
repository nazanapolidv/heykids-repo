// Link público del APK de Android. Todavía no hay un APK publicado: hasta que se
// cargue VITE_ANDROID_APK_URL, la sección de descarga muestra «Próximamente».
export const ANDROID_APK_URL: string | null = import.meta.env.VITE_ANDROID_APK_URL?.trim() || null;
