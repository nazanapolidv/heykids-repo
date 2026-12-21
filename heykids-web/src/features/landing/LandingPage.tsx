import { Nav, type NavPanelLink, type NavSessionStatus } from './components/Nav';
import { Hero } from './components/Hero';
import { Pillars } from './components/Pillars';
import { Testimonials } from './components/Testimonials';
import { PlatformSection } from './components/PlatformSection';
import { Pricing } from './components/Pricing';
import { FAQ } from './components/FAQ';
import { AppDownload } from './components/AppDownload';
import { AboutUs } from './components/AboutUs';
import { Contact } from './components/Contact';
import { Footer } from './components/Footer';

// Landing pública — explica el producto y la visión de seguridad.
// Es la única página accesible sin sesión además de login/registro.

interface LandingPageProps {
  sessionStatus: NavSessionStatus;
  onLogout: () => void;
  panelLink?: NavPanelLink;
}

export function LandingPage({ sessionStatus, onLogout, panelLink }: LandingPageProps) {
  return (
    <div>
      <Nav sessionStatus={sessionStatus} onLogout={onLogout} panelLink={panelLink} />
      <Hero />
      <Pillars />
      <Testimonials />
      <PlatformSection />
      <AppDownload />
      <Pricing />
      <FAQ />
      <AboutUs />
      <Contact />
      <Footer />
    </div>
  );
}
