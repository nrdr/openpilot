#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double rotational_inertia;

void set_rotational_inertia(double x){ rotational_inertia = x;}

double center_to_front;

void set_center_to_front(double x){ center_to_front = x;}

double center_to_rear;

void set_center_to_rear(double x){ center_to_rear = x;}

double stiffness_front;

void set_stiffness_front(double x){ stiffness_front = x;}

double stiffness_rear;

void set_stiffness_rear(double x){ stiffness_rear = x;}
const static double MAHA_THRESH_25 = 3.8414588206941227;
const static double MAHA_THRESH_24 = 5.991464547107981;
const static double MAHA_THRESH_30 = 3.8414588206941227;
const static double MAHA_THRESH_26 = 3.8414588206941227;
const static double MAHA_THRESH_27 = 3.8414588206941227;
const static double MAHA_THRESH_29 = 3.8414588206941227;
const static double MAHA_THRESH_28 = 3.8414588206941227;
const static double MAHA_THRESH_31 = 3.8414588206941227;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_4690730396352700982) {
   out_4690730396352700982[0] = delta_x[0] + nom_x[0];
   out_4690730396352700982[1] = delta_x[1] + nom_x[1];
   out_4690730396352700982[2] = delta_x[2] + nom_x[2];
   out_4690730396352700982[3] = delta_x[3] + nom_x[3];
   out_4690730396352700982[4] = delta_x[4] + nom_x[4];
   out_4690730396352700982[5] = delta_x[5] + nom_x[5];
   out_4690730396352700982[6] = delta_x[6] + nom_x[6];
   out_4690730396352700982[7] = delta_x[7] + nom_x[7];
   out_4690730396352700982[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_5567484581302367735) {
   out_5567484581302367735[0] = -nom_x[0] + true_x[0];
   out_5567484581302367735[1] = -nom_x[1] + true_x[1];
   out_5567484581302367735[2] = -nom_x[2] + true_x[2];
   out_5567484581302367735[3] = -nom_x[3] + true_x[3];
   out_5567484581302367735[4] = -nom_x[4] + true_x[4];
   out_5567484581302367735[5] = -nom_x[5] + true_x[5];
   out_5567484581302367735[6] = -nom_x[6] + true_x[6];
   out_5567484581302367735[7] = -nom_x[7] + true_x[7];
   out_5567484581302367735[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_193567752402851161) {
   out_193567752402851161[0] = 1.0;
   out_193567752402851161[1] = 0.0;
   out_193567752402851161[2] = 0.0;
   out_193567752402851161[3] = 0.0;
   out_193567752402851161[4] = 0.0;
   out_193567752402851161[5] = 0.0;
   out_193567752402851161[6] = 0.0;
   out_193567752402851161[7] = 0.0;
   out_193567752402851161[8] = 0.0;
   out_193567752402851161[9] = 0.0;
   out_193567752402851161[10] = 1.0;
   out_193567752402851161[11] = 0.0;
   out_193567752402851161[12] = 0.0;
   out_193567752402851161[13] = 0.0;
   out_193567752402851161[14] = 0.0;
   out_193567752402851161[15] = 0.0;
   out_193567752402851161[16] = 0.0;
   out_193567752402851161[17] = 0.0;
   out_193567752402851161[18] = 0.0;
   out_193567752402851161[19] = 0.0;
   out_193567752402851161[20] = 1.0;
   out_193567752402851161[21] = 0.0;
   out_193567752402851161[22] = 0.0;
   out_193567752402851161[23] = 0.0;
   out_193567752402851161[24] = 0.0;
   out_193567752402851161[25] = 0.0;
   out_193567752402851161[26] = 0.0;
   out_193567752402851161[27] = 0.0;
   out_193567752402851161[28] = 0.0;
   out_193567752402851161[29] = 0.0;
   out_193567752402851161[30] = 1.0;
   out_193567752402851161[31] = 0.0;
   out_193567752402851161[32] = 0.0;
   out_193567752402851161[33] = 0.0;
   out_193567752402851161[34] = 0.0;
   out_193567752402851161[35] = 0.0;
   out_193567752402851161[36] = 0.0;
   out_193567752402851161[37] = 0.0;
   out_193567752402851161[38] = 0.0;
   out_193567752402851161[39] = 0.0;
   out_193567752402851161[40] = 1.0;
   out_193567752402851161[41] = 0.0;
   out_193567752402851161[42] = 0.0;
   out_193567752402851161[43] = 0.0;
   out_193567752402851161[44] = 0.0;
   out_193567752402851161[45] = 0.0;
   out_193567752402851161[46] = 0.0;
   out_193567752402851161[47] = 0.0;
   out_193567752402851161[48] = 0.0;
   out_193567752402851161[49] = 0.0;
   out_193567752402851161[50] = 1.0;
   out_193567752402851161[51] = 0.0;
   out_193567752402851161[52] = 0.0;
   out_193567752402851161[53] = 0.0;
   out_193567752402851161[54] = 0.0;
   out_193567752402851161[55] = 0.0;
   out_193567752402851161[56] = 0.0;
   out_193567752402851161[57] = 0.0;
   out_193567752402851161[58] = 0.0;
   out_193567752402851161[59] = 0.0;
   out_193567752402851161[60] = 1.0;
   out_193567752402851161[61] = 0.0;
   out_193567752402851161[62] = 0.0;
   out_193567752402851161[63] = 0.0;
   out_193567752402851161[64] = 0.0;
   out_193567752402851161[65] = 0.0;
   out_193567752402851161[66] = 0.0;
   out_193567752402851161[67] = 0.0;
   out_193567752402851161[68] = 0.0;
   out_193567752402851161[69] = 0.0;
   out_193567752402851161[70] = 1.0;
   out_193567752402851161[71] = 0.0;
   out_193567752402851161[72] = 0.0;
   out_193567752402851161[73] = 0.0;
   out_193567752402851161[74] = 0.0;
   out_193567752402851161[75] = 0.0;
   out_193567752402851161[76] = 0.0;
   out_193567752402851161[77] = 0.0;
   out_193567752402851161[78] = 0.0;
   out_193567752402851161[79] = 0.0;
   out_193567752402851161[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_707938458554629274) {
   out_707938458554629274[0] = state[0];
   out_707938458554629274[1] = state[1];
   out_707938458554629274[2] = state[2];
   out_707938458554629274[3] = state[3];
   out_707938458554629274[4] = state[4];
   out_707938458554629274[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_707938458554629274[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_707938458554629274[7] = state[7];
   out_707938458554629274[8] = state[8];
}
void F_fun(double *state, double dt, double *out_5579562914015764355) {
   out_5579562914015764355[0] = 1;
   out_5579562914015764355[1] = 0;
   out_5579562914015764355[2] = 0;
   out_5579562914015764355[3] = 0;
   out_5579562914015764355[4] = 0;
   out_5579562914015764355[5] = 0;
   out_5579562914015764355[6] = 0;
   out_5579562914015764355[7] = 0;
   out_5579562914015764355[8] = 0;
   out_5579562914015764355[9] = 0;
   out_5579562914015764355[10] = 1;
   out_5579562914015764355[11] = 0;
   out_5579562914015764355[12] = 0;
   out_5579562914015764355[13] = 0;
   out_5579562914015764355[14] = 0;
   out_5579562914015764355[15] = 0;
   out_5579562914015764355[16] = 0;
   out_5579562914015764355[17] = 0;
   out_5579562914015764355[18] = 0;
   out_5579562914015764355[19] = 0;
   out_5579562914015764355[20] = 1;
   out_5579562914015764355[21] = 0;
   out_5579562914015764355[22] = 0;
   out_5579562914015764355[23] = 0;
   out_5579562914015764355[24] = 0;
   out_5579562914015764355[25] = 0;
   out_5579562914015764355[26] = 0;
   out_5579562914015764355[27] = 0;
   out_5579562914015764355[28] = 0;
   out_5579562914015764355[29] = 0;
   out_5579562914015764355[30] = 1;
   out_5579562914015764355[31] = 0;
   out_5579562914015764355[32] = 0;
   out_5579562914015764355[33] = 0;
   out_5579562914015764355[34] = 0;
   out_5579562914015764355[35] = 0;
   out_5579562914015764355[36] = 0;
   out_5579562914015764355[37] = 0;
   out_5579562914015764355[38] = 0;
   out_5579562914015764355[39] = 0;
   out_5579562914015764355[40] = 1;
   out_5579562914015764355[41] = 0;
   out_5579562914015764355[42] = 0;
   out_5579562914015764355[43] = 0;
   out_5579562914015764355[44] = 0;
   out_5579562914015764355[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_5579562914015764355[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_5579562914015764355[47] = -dt*stiffness_front*state[0]/state[1];
   out_5579562914015764355[48] = -dt*stiffness_front*state[0]/state[1];
   out_5579562914015764355[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_5579562914015764355[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_5579562914015764355[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_5579562914015764355[52] = dt*stiffness_front*state[0]/state[1];
   out_5579562914015764355[53] = -9.8100000000000005*dt;
   out_5579562914015764355[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_5579562914015764355[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_5579562914015764355[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_5579562914015764355[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_5579562914015764355[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_5579562914015764355[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_5579562914015764355[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_5579562914015764355[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_5579562914015764355[62] = 0;
   out_5579562914015764355[63] = 0;
   out_5579562914015764355[64] = 0;
   out_5579562914015764355[65] = 0;
   out_5579562914015764355[66] = 0;
   out_5579562914015764355[67] = 0;
   out_5579562914015764355[68] = 0;
   out_5579562914015764355[69] = 0;
   out_5579562914015764355[70] = 1;
   out_5579562914015764355[71] = 0;
   out_5579562914015764355[72] = 0;
   out_5579562914015764355[73] = 0;
   out_5579562914015764355[74] = 0;
   out_5579562914015764355[75] = 0;
   out_5579562914015764355[76] = 0;
   out_5579562914015764355[77] = 0;
   out_5579562914015764355[78] = 0;
   out_5579562914015764355[79] = 0;
   out_5579562914015764355[80] = 1;
}
void h_25(double *state, double *unused, double *out_4880836962325941942) {
   out_4880836962325941942[0] = state[6];
}
void H_25(double *state, double *unused, double *out_4710124072781813679) {
   out_4710124072781813679[0] = 0;
   out_4710124072781813679[1] = 0;
   out_4710124072781813679[2] = 0;
   out_4710124072781813679[3] = 0;
   out_4710124072781813679[4] = 0;
   out_4710124072781813679[5] = 0;
   out_4710124072781813679[6] = 1;
   out_4710124072781813679[7] = 0;
   out_4710124072781813679[8] = 0;
}
void h_24(double *state, double *unused, double *out_8285826937416574190) {
   out_8285826937416574190[0] = state[4];
   out_8285826937416574190[1] = state[5];
}
void H_24(double *state, double *unused, double *out_6887338496388963652) {
   out_6887338496388963652[0] = 0;
   out_6887338496388963652[1] = 0;
   out_6887338496388963652[2] = 0;
   out_6887338496388963652[3] = 0;
   out_6887338496388963652[4] = 1;
   out_6887338496388963652[5] = 0;
   out_6887338496388963652[6] = 0;
   out_6887338496388963652[7] = 0;
   out_6887338496388963652[8] = 0;
   out_6887338496388963652[9] = 0;
   out_6887338496388963652[10] = 0;
   out_6887338496388963652[11] = 0;
   out_6887338496388963652[12] = 0;
   out_6887338496388963652[13] = 0;
   out_6887338496388963652[14] = 1;
   out_6887338496388963652[15] = 0;
   out_6887338496388963652[16] = 0;
   out_6887338496388963652[17] = 0;
}
void h_30(double *state, double *unused, double *out_8518286490579964292) {
   out_8518286490579964292[0] = state[4];
}
void H_30(double *state, double *unused, double *out_7228457031289062306) {
   out_7228457031289062306[0] = 0;
   out_7228457031289062306[1] = 0;
   out_7228457031289062306[2] = 0;
   out_7228457031289062306[3] = 0;
   out_7228457031289062306[4] = 1;
   out_7228457031289062306[5] = 0;
   out_7228457031289062306[6] = 0;
   out_7228457031289062306[7] = 0;
   out_7228457031289062306[8] = 0;
}
void h_26(double *state, double *unused, double *out_278022973686032848) {
   out_278022973686032848[0] = state[7];
}
void H_26(double *state, double *unused, double *out_968620753907757455) {
   out_968620753907757455[0] = 0;
   out_968620753907757455[1] = 0;
   out_968620753907757455[2] = 0;
   out_968620753907757455[3] = 0;
   out_968620753907757455[4] = 0;
   out_968620753907757455[5] = 0;
   out_968620753907757455[6] = 0;
   out_968620753907757455[7] = 1;
   out_968620753907757455[8] = 0;
}
void h_27(double *state, double *unused, double *out_8499489592665266951) {
   out_8499489592665266951[0] = state[3];
}
void H_27(double *state, double *unused, double *out_8994692971236546093) {
   out_8994692971236546093[0] = 0;
   out_8994692971236546093[1] = 0;
   out_8994692971236546093[2] = 0;
   out_8994692971236546093[3] = 1;
   out_8994692971236546093[4] = 0;
   out_8994692971236546093[5] = 0;
   out_8994692971236546093[6] = 0;
   out_8994692971236546093[7] = 0;
   out_8994692971236546093[8] = 0;
}
void h_29(double *state, double *unused, double *out_3780140441073150362) {
   out_3780140441073150362[0] = state[1];
}
void H_29(double *state, double *unused, double *out_7738688375603454490) {
   out_7738688375603454490[0] = 0;
   out_7738688375603454490[1] = 1;
   out_7738688375603454490[2] = 0;
   out_7738688375603454490[3] = 0;
   out_7738688375603454490[4] = 0;
   out_7738688375603454490[5] = 0;
   out_7738688375603454490[6] = 0;
   out_7738688375603454490[7] = 0;
   out_7738688375603454490[8] = 0;
}
void h_28(double *state, double *unused, double *out_3497816325004421306) {
   out_3497816325004421306[0] = state[0];
}
void H_28(double *state, double *unused, double *out_2656289358533923916) {
   out_2656289358533923916[0] = 1;
   out_2656289358533923916[1] = 0;
   out_2656289358533923916[2] = 0;
   out_2656289358533923916[3] = 0;
   out_2656289358533923916[4] = 0;
   out_2656289358533923916[5] = 0;
   out_2656289358533923916[6] = 0;
   out_2656289358533923916[7] = 0;
   out_2656289358533923916[8] = 0;
}
void h_31(double *state, double *unused, double *out_5482255119939305496) {
   out_5482255119939305496[0] = state[8];
}
void H_31(double *state, double *unused, double *out_342412651674405979) {
   out_342412651674405979[0] = 0;
   out_342412651674405979[1] = 0;
   out_342412651674405979[2] = 0;
   out_342412651674405979[3] = 0;
   out_342412651674405979[4] = 0;
   out_342412651674405979[5] = 0;
   out_342412651674405979[6] = 0;
   out_342412651674405979[7] = 0;
   out_342412651674405979[8] = 1;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_25, H_25, NULL, in_z, in_R, in_ea, MAHA_THRESH_25);
}
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<2, 3, 0>(in_x, in_P, h_24, H_24, NULL, in_z, in_R, in_ea, MAHA_THRESH_24);
}
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_30, H_30, NULL, in_z, in_R, in_ea, MAHA_THRESH_30);
}
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_26, H_26, NULL, in_z, in_R, in_ea, MAHA_THRESH_26);
}
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_27, H_27, NULL, in_z, in_R, in_ea, MAHA_THRESH_27);
}
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_29, H_29, NULL, in_z, in_R, in_ea, MAHA_THRESH_29);
}
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_28, H_28, NULL, in_z, in_R, in_ea, MAHA_THRESH_28);
}
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_31, H_31, NULL, in_z, in_R, in_ea, MAHA_THRESH_31);
}
void car_err_fun(double *nom_x, double *delta_x, double *out_4690730396352700982) {
  err_fun(nom_x, delta_x, out_4690730396352700982);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_5567484581302367735) {
  inv_err_fun(nom_x, true_x, out_5567484581302367735);
}
void car_H_mod_fun(double *state, double *out_193567752402851161) {
  H_mod_fun(state, out_193567752402851161);
}
void car_f_fun(double *state, double dt, double *out_707938458554629274) {
  f_fun(state,  dt, out_707938458554629274);
}
void car_F_fun(double *state, double dt, double *out_5579562914015764355) {
  F_fun(state,  dt, out_5579562914015764355);
}
void car_h_25(double *state, double *unused, double *out_4880836962325941942) {
  h_25(state, unused, out_4880836962325941942);
}
void car_H_25(double *state, double *unused, double *out_4710124072781813679) {
  H_25(state, unused, out_4710124072781813679);
}
void car_h_24(double *state, double *unused, double *out_8285826937416574190) {
  h_24(state, unused, out_8285826937416574190);
}
void car_H_24(double *state, double *unused, double *out_6887338496388963652) {
  H_24(state, unused, out_6887338496388963652);
}
void car_h_30(double *state, double *unused, double *out_8518286490579964292) {
  h_30(state, unused, out_8518286490579964292);
}
void car_H_30(double *state, double *unused, double *out_7228457031289062306) {
  H_30(state, unused, out_7228457031289062306);
}
void car_h_26(double *state, double *unused, double *out_278022973686032848) {
  h_26(state, unused, out_278022973686032848);
}
void car_H_26(double *state, double *unused, double *out_968620753907757455) {
  H_26(state, unused, out_968620753907757455);
}
void car_h_27(double *state, double *unused, double *out_8499489592665266951) {
  h_27(state, unused, out_8499489592665266951);
}
void car_H_27(double *state, double *unused, double *out_8994692971236546093) {
  H_27(state, unused, out_8994692971236546093);
}
void car_h_29(double *state, double *unused, double *out_3780140441073150362) {
  h_29(state, unused, out_3780140441073150362);
}
void car_H_29(double *state, double *unused, double *out_7738688375603454490) {
  H_29(state, unused, out_7738688375603454490);
}
void car_h_28(double *state, double *unused, double *out_3497816325004421306) {
  h_28(state, unused, out_3497816325004421306);
}
void car_H_28(double *state, double *unused, double *out_2656289358533923916) {
  H_28(state, unused, out_2656289358533923916);
}
void car_h_31(double *state, double *unused, double *out_5482255119939305496) {
  h_31(state, unused, out_5482255119939305496);
}
void car_H_31(double *state, double *unused, double *out_342412651674405979) {
  H_31(state, unused, out_342412651674405979);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_rotational_inertia(double x) {
  set_rotational_inertia(x);
}
void car_set_center_to_front(double x) {
  set_center_to_front(x);
}
void car_set_center_to_rear(double x) {
  set_center_to_rear(x);
}
void car_set_stiffness_front(double x) {
  set_stiffness_front(x);
}
void car_set_stiffness_rear(double x) {
  set_stiffness_rear(x);
}
}

const EKF car = {
  .name = "car",
  .kinds = { 25, 24, 30, 26, 27, 29, 28, 31 },
  .feature_kinds = {  },
  .f_fun = car_f_fun,
  .F_fun = car_F_fun,
  .err_fun = car_err_fun,
  .inv_err_fun = car_inv_err_fun,
  .H_mod_fun = car_H_mod_fun,
  .predict = car_predict,
  .hs = {
    { 25, car_h_25 },
    { 24, car_h_24 },
    { 30, car_h_30 },
    { 26, car_h_26 },
    { 27, car_h_27 },
    { 29, car_h_29 },
    { 28, car_h_28 },
    { 31, car_h_31 },
  },
  .Hs = {
    { 25, car_H_25 },
    { 24, car_H_24 },
    { 30, car_H_30 },
    { 26, car_H_26 },
    { 27, car_H_27 },
    { 29, car_H_29 },
    { 28, car_H_28 },
    { 31, car_H_31 },
  },
  .updates = {
    { 25, car_update_25 },
    { 24, car_update_24 },
    { 30, car_update_30 },
    { 26, car_update_26 },
    { 27, car_update_27 },
    { 29, car_update_29 },
    { 28, car_update_28 },
    { 31, car_update_31 },
  },
  .Hes = {
  },
  .sets = {
    { "rotational_inertia", car_set_rotational_inertia },
    { "center_to_front", car_set_center_to_front },
    { "center_to_rear", car_set_center_to_rear },
    { "stiffness_front", car_set_stiffness_front },
    { "stiffness_rear", car_set_stiffness_rear },
  },
  .extra_routines = {
  },
};

ekf_lib_init(car)
