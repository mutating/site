import { Link } from "react-router-dom";
import { useSession } from "../lib/session";
import { useI18n } from "../lib/i18n";
import { Heading, Icon } from "../components/UI";

export function Overview() {
  const { user } = useSession();
  const { t } = useI18n();
  const name = user!.first_name || user!.nickname || user!.email;
  return (
    <>
      <Heading index={`01 / ${t("home")}`} title={`${t("hello")}, ${name}`}>
        {t("overviewLead")}
      </Heading>
      <div className="product-grid">
        <Link className="product-card compute-product" to="/compute">
          <span className="eyebrow">02 / {t("computeTag")}</span>
          <div className="product-card-title">
            <h2>{t("computeName")}</h2>
            <Icon name="compute" size={50} />
          </div>
          <p>{t("computeDescription")}</p>
          <span className="product-arrow">
            <Icon name="arrow" />
          </span>
        </Link>
        <Link className="product-card cloud-product" to="/cloud">
          <span className="eyebrow">03 / {t("cloudTag")}</span>
          <div className="product-card-title">
            <h2>{t("cloud")}</h2>
            <Icon name="cloud" size={50} />
          </div>
          <p>{t("cloudLead")}</p>
          <span className="badge">{t("soon")}</span>
        </Link>
      </div>
    </>
  );
}
